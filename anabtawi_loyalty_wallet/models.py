import logging
import re
import secrets
from datetime import timedelta
from urllib.parse import urlencode

from odoo import _, fields, models
from odoo.exceptions import AccessError, UserError
from .provider import PassKit

_logger = logging.getLogger(__name__)


class Program(models.Model):
    _inherit = "loyalty.program"

    an_wallet_enabled = fields.Boolean("عنبتاوي • بطاقة الهاتف", copy=False)
    an_wa_template_id = fields.Many2one("whatsapp.template", string="قالب واتساب للبطاقة",
        domain="[('model', '=', 'res.partner'), ('status', '=', 'approved')]", copy=False)


class Partner(models.Model):
    _inherit = "res.partner"

    an_birth_date = fields.Date("تاريخ الميلاد")
    an_residence_area = fields.Char("منطقة السكن")

    def _wallet_card(self):
        self.ensure_one()
        if not self.env.user.has_group("point_of_sale.group_pos_user"):
            raise AccessError(_("POS access required."))
        self.check_access("write")
        if not self.phone:
            raise UserError(_("Enter the customer phone number first."))
        programs = self.env["loyalty.program"].search([
            ("an_wallet_enabled", "=", True), ("program_type", "=", "loyalty"),
            ("pos_ok", "=", True), ("company_id", "in", [False, self.env.company.id])])
        if len(programs) != 1:
            raise UserError(_("Enable exactly one Anabtawi wallet loyalty program for this company."))
        self.env.cr.execute("SELECT id FROM res_partner WHERE id=%s FOR UPDATE", [self.id])
        cards = self.env["loyalty.card"].sudo().search([
            ("program_id", "=", programs.id), ("partner_id", "=", self.id)], limit=2)
        if len(cards) > 1:
            raise UserError(_("Resolve the duplicate loyalty cards before issuing a wallet pass."))
        card = cards or self.env["loyalty.card"].sudo().with_context(action_no_send_mail=True).create({
            "program_id": programs.id, "partner_id": self.id})
        if not card.an_wallet_token:
            card.an_wallet_token = secrets.token_urlsafe(32)
        return card

    def action_an_wallet_preview(self):
        card = self._wallet_card()
        return {"type": "ir.actions.act_url", "url": card._wallet_path(), "target": "new"}

    def action_an_wallet_whatsapp(self):
        card = self._wallet_card()
        base = self.env["ir.config_parameter"].sudo().get_param("anabtawi_wallet.public_url")
        if not base:
            raise UserError(_("Set anabtawi_wallet.public_url to this database public address."))
        url = base.rstrip("/") + card._wallet_path()
        template = card.program_id.an_wa_template_id
        if template:
            if template.status != "approved" or template.model != "res.partner" or template.phone_field != "phone":
                raise UserError(_("Select an approved Contacts template using the phone field."))
            composer = self.env["whatsapp.composer"].with_context(
                active_model=self._name, active_id=self.id, active_ids=self.ids,
                default_wa_template_id=template.id).create({
                    "res_model": self._name, "res_ids": str(self.ids),
                    "wa_template_id": template.id})
            if composer.number_of_free_text != 1:
                raise UserError(_("The template must contain one free-text body variable for the link."))
            composer.free_text_1 = url
            composer._send_whatsapp_template(force_send_by_cron=True)
            return {"type": "ir.actions.client", "tag": "display_notification",
                    "params": {"message": _("Wallet invitation queued for WhatsApp."), "type": "success"}}
        phone = self._phone_format(fname="phone", force_format="E164")
        if not phone or not re.fullmatch(r"\+[1-9]\d{6,14}", phone):
            raise UserError(_("Enter a valid international phone number."))
        message = "بطاقة نقاط عنبتاوي الخاصة بك — افتح الرابط لإضافة البطاقة إلى محفظتك:\n" + url
        return {"type": "ir.actions.act_url", "target": "new",
                "url": f"https://wa.me/{phone[1:]}?" + urlencode({"text": message})}


class Card(models.Model):
    _inherit = "loyalty.card"

    an_wallet_token = fields.Char(copy=False, index="btree_not_null", groups="base.group_system")
    an_wallet_member = fields.Char(copy=False, groups="base.group_system")
    an_wallet_pending = fields.Boolean(copy=False, groups="base.group_system")
    an_wallet_retry = fields.Datetime(copy=False, groups="base.group_system")

    def _wallet_path(self):
        self.ensure_one()
        return "/anabtawi/wallet/" + self.an_wallet_token

    def _wallet_issue(self, provider):
        self.ensure_one()
        self.env.cr.execute("SELECT id FROM loyalty_card WHERE id=%s FOR UPDATE", [self.id])
        self.invalidate_recordset(["an_wallet_member", "points"])
        if not self.an_wallet_member:
            self.an_wallet_member = provider.issue(self)
            self.an_wallet_pending = True
        return provider.url(self.an_wallet_member)

    def write(self, vals):
        if "points" in vals:
            issued = self.sudo().filtered("an_wallet_member")
            if issued:
                super(Card, issued).write({"an_wallet_pending": True, "an_wallet_retry": False})
        return super().write(vals)

    def _cron_sync_wallet(self):
        provider = PassKit(self.env)
        if not provider.enabled:
            return
        self.env.cr.execute("""
            SELECT id FROM loyalty_card WHERE active AND an_wallet_pending
              AND an_wallet_member IS NOT NULL
              AND (an_wallet_retry IS NULL OR an_wallet_retry <= NOW() AT TIME ZONE 'UTC')
            ORDER BY id LIMIT 30 FOR UPDATE SKIP LOCKED""")
        for (card_id,) in self.env.cr.fetchall():
            card = self.sudo().browse(card_id)
            try:
                provider.set_points(card.an_wallet_member, card.points)
            except UserError:
                _logger.warning("Wallet synchronization deferred for card %s", card.id)
                card.an_wallet_retry = fields.Datetime.now() + timedelta(minutes=5)
            else:
                card.write({"an_wallet_pending": False, "an_wallet_retry": False})

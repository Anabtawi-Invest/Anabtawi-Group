# -*- coding: utf-8 -*-
import re
import uuid
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


def normalize_jo_mobile(mobile):
    """Normalize mobile numbers (including +962 / 07x) for consistent lookup."""
    if not mobile:
        return ""
    digits = re.sub(r"[^\d+]", "", mobile.strip())
    if digits.startswith("00"):
        digits = "+" + digits[2:]
    if digits.startswith("07") and len(digits) == 10:
        digits = "+962" + digits[1:]
    elif digits.startswith("962") and not digits.startswith("+"):
        digits = "+" + digits
    elif digits.startswith("7") and len(digits) == 9:
        digits = "+962" + digits
    return digits


class ResPartner(models.Model):
    _inherit = "res.partner"

    is_loyalty_member = fields.Boolean(
        string="Loyalty Member",
        default=False,
        index=True,
    )
    loyalty_qr_token = fields.Char(
        string="Loyalty QR Token",
        copy=False,
        index=True,
        readonly=True,
    )
    loyalty_mobile_normalized = fields.Char(
        string="Normalized Phone",
        compute="_compute_loyalty_mobile_normalized",
        store=True,
        index=True,
    )
    loyalty_join_date = fields.Datetime(string="Loyalty Join Date", readonly=True)
    loyalty_join_branch_id = fields.Many2one("pos.config", string="Registration Branch", readonly=True)
    loyalty_birthday = fields.Date(string="Birthday")
    loyalty_discovery_source = fields.Selection(
        [
            ("in_store", "In-Store QR / Cashier"),
            ("instagram", "Instagram / Social Media"),
            ("friend", "Friend / Family"),
            ("website", "Website / Online"),
            ("other", "Other"),
        ],
        string="How Did You Find Us?",
    )
    loyalty_private_note = fields.Text(
        string="Team Private Note",
        groups="retail_loyalty_ext.group_loyalty_user",
    )
    loyalty_card_ids = fields.One2many(
        "loyalty.card",
        "partner_id",
        string="Odoo Loyalty Cards",
    )
    loyalty_points_balance = fields.Float(
        string="Available Points",
        compute="_compute_standard_loyalty_points",
        store=True,
        digits=(16, 2),
    )
    loyalty_lifetime_points = fields.Float(
        string="Lifetime Earned Points",
        compute="_compute_standard_loyalty_points",
        store=True,
        digits=(16, 2),
    )
    loyalty_primary_code = fields.Char(
        string="Primary Card Code",
        compute="_compute_standard_loyalty_points",
        store=True,
    )
    loyalty_last_visit_date = fields.Datetime(
        string="Last POS Visit",
        compute="_compute_loyalty_last_visit",
        store=True,
    )
    loyalty_tier_id = fields.Many2one(
        "retail.loyalty.tier",
        string="Membership Tier",
        index=True,
    )
    loyalty_tier_history_ids = fields.One2many(
        "retail.loyalty.tier.history",
        "partner_id",
        string="Tier History",
    )

    _sql_constraints = [
        (
            "loyalty_qr_token_uniq",
            "unique(loyalty_qr_token)",
            "Loyalty QR Token must be unique!",
        ),
    ]

    @api.depends("phone")
    def _compute_loyalty_mobile_normalized(self):
        for partner in self:
            partner.loyalty_mobile_normalized = normalize_jo_mobile(partner.phone or "")

    @api.depends("loyalty_card_ids.points", "loyalty_card_ids.lifetime_points", "loyalty_card_ids.code")
    def _compute_standard_loyalty_points(self):
        for partner in self:
            cards = partner.loyalty_card_ids.filtered(
                lambda c: c.program_id.program_type == "loyalty" and c.program_id.active
            )
            if not cards:
                cards = partner.loyalty_card_ids
            partner.loyalty_points_balance = round(sum(cards.mapped("points")), 2)
            partner.loyalty_lifetime_points = round(sum(cards.mapped("lifetime_points")), 2)
            partner.loyalty_primary_code = cards[0].code if cards else False

    @api.depends("pos_order_ids.date_order", "pos_order_ids.state")
    def _compute_loyalty_last_visit(self):
        for partner in self:
            orders = partner.pos_order_ids.filtered(lambda o: o.state in ("paid", "done", "invoiced"))
            partner.loyalty_last_visit_date = max(orders.mapped("date_order")) if orders else False

    def _get_or_create_standard_loyalty_card(self, branch_id=False):
        """Return the member's primary standard Odoo loyalty.card, creating one if needed."""
        self.ensure_one()
        Card = self.env["loyalty.card"].sudo()
        Program = self.env["loyalty.program"].sudo()

        card = Card.search(
            [
                ("partner_id", "=", self.id),
                ("program_id.program_type", "=", "loyalty"),
                ("program_id.active", "=", True),
            ],
            limit=1,
        )
        if not card:
            prog = Program.search(
                [("program_type", "=", "loyalty"), ("active", "=", True), ("is_default_qr_program", "=", True)],
                limit=1,
            ) or Program.search([("program_type", "=", "loyalty"), ("active", "=", True)], limit=1)
            if prog:
                card = Card.create(
                    {
                        "partner_id": self.id,
                        "program_id": prog.id,
                        "points": 0.0,
                        "loyalty_join_branch_id": branch_id,
                    }
                )
        return card

    def action_enroll_loyalty(self, branch_id=False):
        """Enroll a partner and issue a standard Odoo loyalty.card + QR token."""
        now = fields.Datetime.now()
        for partner in self:
            vals = {}
            if not partner.is_loyalty_member:
                vals["is_loyalty_member"] = True
            if not partner.loyalty_qr_token:
                vals["loyalty_qr_token"] = uuid.uuid4().hex
            if not partner.loyalty_join_date:
                vals["loyalty_join_date"] = now
            if branch_id and not partner.loyalty_join_branch_id:
                vals["loyalty_join_branch_id"] = branch_id
            if vals:
                partner.write(vals)
            partner._get_or_create_standard_loyalty_card(branch_id=branch_id)
            partner._evaluate_loyalty_tier()
        return True

    def award_bonus_points(self, points, description="", branch_id=False):
        """Add bonus points directly onto the member's standard Odoo loyalty.card."""
        self.ensure_one()
        if points <= 0:
            return False
        card = self._get_or_create_standard_loyalty_card(branch_id=branch_id)
        if not card:
            return False
        card.write({"points": card.points + round(points, 2)})
        if description:
            self.message_post(body=f"{description} (+{points:g} pts)")
        return card

    @api.model
    def find_or_create_loyalty_member(
        self, mobile, name=None, birthday=None, discovery_source=None, branch_id=False
    ):
        norm = normalize_jo_mobile(mobile)
        if not norm:
            raise ValidationError(_("A valid phone number is required."))

        partner = self.sudo().search([("loyalty_mobile_normalized", "=", norm)], limit=1)
        if not partner:
            vals = {
                "name": (name or "").strip() or norm,
                "phone": norm,
            }
            if birthday:
                vals["loyalty_birthday"] = birthday
            if discovery_source:
                vals["loyalty_discovery_source"] = discovery_source
            partner = self.sudo().create(vals)
        else:
            update_vals = {}
            if name and partner.name == partner.loyalty_mobile_normalized:
                update_vals["name"] = name.strip()
            if birthday and not partner.loyalty_birthday:
                update_vals["loyalty_birthday"] = birthday
            if discovery_source and not partner.loyalty_discovery_source:
                update_vals["loyalty_discovery_source"] = discovery_source
            if update_vals:
                partner.sudo().write(update_vals)

        partner.sudo().action_enroll_loyalty(branch_id=branch_id)
        return partner

    def _on_standard_loyalty_changed(self):
        self._evaluate_loyalty_tier()
        self._mark_wallet_passes_for_sync()

    def _evaluate_loyalty_tier(self):
        Tier = self.env["retail.loyalty.tier"].sudo()
        History = self.env["retail.loyalty.tier.history"].sudo()
        tiers = Tier.search([("active", "=", True)], order="min_lifetime_points desc")
        if not tiers:
            return
        for partner in self:
            if not partner.is_loyalty_member:
                continue
            target_tier = False
            for tier in tiers:
                if partner.loyalty_lifetime_points >= tier.min_lifetime_points:
                    target_tier = tier
                    break
            if not target_tier:
                target_tier = tiers[-1]
            if target_tier and partner.loyalty_tier_id != target_tier:
                old_tier = partner.loyalty_tier_id
                partner.sudo().write({"loyalty_tier_id": target_tier.id})
                History.create(
                    {
                        "partner_id": partner.id,
                        "old_tier_id": old_tier.id if old_tier else False,
                        "new_tier_id": target_tier.id,
                        "lifetime_points_at_change": partner.loyalty_lifetime_points,
                    }
                )

    def get_loyalty_card_url(self):
        self.ensure_one()
        base_url = self.env["ir.config_parameter"].sudo().get_param("web.base.url", "")
        return f"{base_url}/loyalty/card/{self.loyalty_qr_token}"

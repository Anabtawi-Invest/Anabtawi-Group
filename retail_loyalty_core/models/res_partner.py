# -*- coding: utf-8 -*-
import re
import uuid
from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError


def normalize_jo_mobile(mobile):
    """Normalize mobile numbers (especially Jordanian +962 / 07x) for consistent lookup."""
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
        tracking=True,
    )
    loyalty_member_code = fields.Char(
        string="Membership Number",
        copy=False,
        index=True,
        readonly=True,
    )
    loyalty_qr_token = fields.Char(
        string="Loyalty QR Token",
        copy=False,
        index=True,
        readonly=True,
    )
    loyalty_mobile_normalized = fields.Char(
        string="Normalized Mobile",
        compute="_compute_loyalty_mobile_normalized",
        store=True,
        index=True,
    )
    loyalty_join_date = fields.Datetime(
        string="Loyalty Join Date",
        readonly=True,
    )
    loyalty_join_branch_id = fields.Many2one(
        "pos.config",
        string="Registration Branch",
        readonly=True,
    )
    loyalty_birthday = fields.Date(
        string="Birthday",
    )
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
        groups="retail_loyalty_core.group_loyalty_user",
        help="Internal staff notes about customer preferences (not visible to customer).",
    )
    loyalty_points_balance = fields.Float(
        string="Available Points",
        compute="_compute_loyalty_points",
        store=True,
        digits=(16, 2),
    )
    loyalty_lifetime_points = fields.Float(
        string="Lifetime Earned Points",
        compute="_compute_loyalty_points",
        store=True,
        digits=(16, 2),
        help="Total points earned over all time (used for membership tier qualification).",
    )
    loyalty_points_redeemed = fields.Float(
        string="Total Redeemed Points",
        compute="_compute_loyalty_points",
        store=True,
        digits=(16, 2),
    )
    loyalty_last_visit_date = fields.Datetime(
        string="Last Loyalty Visit",
        compute="_compute_loyalty_activity",
        store=True,
    )
    loyalty_visit_count = fields.Integer(
        string="Loyalty Visits",
        compute="_compute_loyalty_activity",
        store=True,
    )
    loyalty_ledger_ids = fields.One2many(
        "retail.loyalty.ledger",
        "partner_id",
        string="Points Ledger",
    )
    loyalty_stamp_card_ids = fields.One2many(
        "retail.loyalty.stamp.card",
        "partner_id",
        string="Stamp Cards",
    )

    _sql_constraints = [
        (
            "loyalty_member_code_uniq",
            "unique(loyalty_member_code)",
            "Loyalty Membership Number must be unique!",
        ),
        (
            "loyalty_qr_token_uniq",
            "unique(loyalty_qr_token)",
            "Loyalty QR Token must be unique!",
        ),
    ]

    @api.depends("phone")
    def _compute_loyalty_mobile_normalized(self):
        for partner in self:
            raw = partner.phone or ""
            partner.loyalty_mobile_normalized = normalize_jo_mobile(raw)

    @api.depends("loyalty_ledger_ids.points", "loyalty_ledger_ids.transaction_type")
    def _compute_loyalty_points(self):
        for partner in self:
            balance = 0.0
            lifetime = 0.0
            redeemed = 0.0
            for line in partner.loyalty_ledger_ids:
                balance += line.points
                if line.transaction_type in ("earn", "bonus", "birthday", "winback"):
                    lifetime += max(0.0, line.points)
                elif line.transaction_type == "refund" and line.points < 0:
                    lifetime = max(0.0, lifetime + line.points)
                elif line.transaction_type == "redeem" and line.points < 0:
                    redeemed += abs(line.points)
            partner.loyalty_points_balance = max(0.0, round(balance, 2))
            partner.loyalty_lifetime_points = max(0.0, round(lifetime, 2))
            partner.loyalty_points_redeemed = round(redeemed, 2)

    @api.depends("loyalty_ledger_ids.create_date", "loyalty_ledger_ids.transaction_type")
    def _compute_loyalty_activity(self):
        for partner in self:
            purchase_lines = partner.loyalty_ledger_ids.filtered(
                lambda l: l.transaction_type in ("earn", "redeem")
            )
            if purchase_lines:
                partner.loyalty_last_visit_date = max(purchase_lines.mapped("create_date"))
                partner.loyalty_visit_count = len(
                    purchase_lines.filtered(lambda l: l.transaction_type == "earn")
                )
            else:
                partner.loyalty_last_visit_date = False
                partner.loyalty_visit_count = 0

    def action_enroll_loyalty(self, branch_id=False):
        """Enroll a partner into Retail Loyalty with a unique member code & QR token."""
        seq = self.env["ir.sequence"]
        now = fields.Datetime.now()
        Program = self.env["retail.loyalty.program"].sudo()
        for partner in self:
            is_first_enroll = not partner.is_loyalty_member
            vals = {}
            if is_first_enroll:
                vals["is_loyalty_member"] = True
            if not partner.loyalty_member_code:
                vals["loyalty_member_code"] = seq.next_by_code("retail.loyalty.member")
            if not partner.loyalty_qr_token:
                vals["loyalty_qr_token"] = uuid.uuid4().hex
            if not partner.loyalty_join_date:
                vals["loyalty_join_date"] = now
            if branch_id and not partner.loyalty_join_branch_id:
                vals["loyalty_join_branch_id"] = branch_id
            if vals:
                partner.write(vals)
            if is_first_enroll:
                welcome_progs = Program.search(
                    [("active", "=", True), ("program_type", "=", "welcome")]
                )
                for wp in welcome_progs:
                    if wp.branch_ids and branch_id and branch_id not in wp.branch_ids.ids:
                        continue
                    if wp.welcome_points > 0:
                        partner.award_loyalty_points(
                            points=wp.welcome_points,
                            transaction_type="bonus",
                            description=_("Welcome Bonus: %s", wp.name),
                            branch_id=branch_id,
                        )
        return True

    @api.model
    def find_or_create_loyalty_member(
        self, mobile, name=None, birthday=None, discovery_source=None, branch_id=False
    ):
        """Lookup by normalized mobile or create & enroll a new loyalty member."""
        norm = normalize_jo_mobile(mobile)
        if not norm:
            raise ValidationError(_("A valid mobile number is required."))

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

    def award_loyalty_points(
        self,
        points,
        transaction_type="earn",
        description="",
        branch_id=False,
        pos_order_id=False,
        sale_order_id=False,
        amount_spent=0.0,
        is_quiet_hour=False,
    ):
        """Add a positive points entry to the ledger and trigger post-update hooks."""
        self.ensure_one()
        if points <= 0:
            return False
        if not self.is_loyalty_member:
            self.action_enroll_loyalty(branch_id=branch_id)

        ledger = self.env["retail.loyalty.ledger"].sudo().create(
            {
                "partner_id": self.id,
                "points": round(points, 2),
                "transaction_type": transaction_type,
                "description": description or _("Points earned"),
                "branch_id": branch_id,
                "pos_order_id": pos_order_id,
                "sale_order_id": sale_order_id,
                "amount_spent": amount_spent,
                "is_quiet_hour": is_quiet_hour,
            }
        )
        self._on_loyalty_points_changed()
        return ledger

    def redeem_loyalty_points(
        self,
        points,
        reward_id=False,
        description="",
        branch_id=False,
        pos_order_id=False,
        sale_order_id=False,
    ):
        """Deduct points for a reward redemption after checking available balance."""
        self.ensure_one()
        if points <= 0:
            raise ValidationError(_("Redemption points must be positive."))
        if self.loyalty_points_balance < points:
            raise UserError(
                _(
                    "Insufficient loyalty points. Available: %(avail).2f, Required: %(req).2f",
                    avail=self.loyalty_points_balance,
                    req=points,
                )
            )
        ledger = self.env["retail.loyalty.ledger"].sudo().create(
            {
                "partner_id": self.id,
                "points": -abs(round(points, 2)),
                "transaction_type": "redeem",
                "reward_id": reward_id,
                "description": description or _("Reward redeemed"),
                "branch_id": branch_id,
                "pos_order_id": pos_order_id,
                "sale_order_id": sale_order_id,
            }
        )
        self._on_loyalty_points_changed()
        return ledger

    def _on_loyalty_points_changed(self):
        """Extension hook for tiers (retail_loyalty_tiers) and wallet push updates (retail_loyalty_wallet)."""
        return True

    def get_loyalty_card_url(self):
        self.ensure_one()
        base_url = self.env["ir.config_parameter"].sudo().get_param("web.base.url", "")
        return f"{base_url}/loyalty/card/{self.loyalty_qr_token}"

# -*- coding: utf-8 -*-
from datetime import datetime
import pytz
from odoo import api, fields, models, _


class RetailLoyaltyQuietHour(models.Model):
    _name = "retail.loyalty.quiet.hour"
    _description = "Quiet-Hour Bonus Points Schedule"
    _order = "id"

    name = fields.Char(string="Promotion Name", required=True)
    active = fields.Boolean(default=True)
    multiplier = fields.Float(string="Points Multiplier", default=2.0, required=True)
    mon = fields.Boolean("Monday")
    tue = fields.Boolean("Tuesday", default=True)
    wed = fields.Boolean("Wednesday", default=True)
    thu = fields.Boolean("Thursday", default=True)
    fri = fields.Boolean("Friday")
    sat = fields.Boolean("Saturday")
    sun = fields.Boolean("Sunday")
    hour_from = fields.Float(string="From Hour (24h)", default=14.0, required=True)
    hour_to = fields.Float(string="To Hour (24h)", default=17.0, required=True)
    branch_ids = fields.Many2many(
        "pos.config",
        string="Applicable Branches",
        help="Leave empty to apply across all branches.",
    )

    @api.model
    def get_active_multiplier(self, branch_id=False, dt=None):
        tz = pytz.timezone(self.env.user.tz or "Asia/Amman")
        now = (dt or datetime.now()).astimezone(tz) if (dt and dt.tzinfo) else datetime.now(tz)
        day_fields = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
        day_field = day_fields[now.weekday()]
        current_hour = now.hour + now.minute / 60.0

        rules = self.search([("active", "=", True), (day_field, "=", True)])
        best_mult = 1.0
        for rule in rules:
            if rule.branch_ids and branch_id and branch_id not in rule.branch_ids.ids:
                continue
            if rule.hour_from <= current_hour <= rule.hour_to:
                best_mult = max(best_mult, rule.multiplier)
        return best_mult


class PosOrderBonusExt(models.Model):
    _inherit = "pos.order"

    retail_bonus_processed = fields.Boolean(default=False, copy=False)

    def _apply_tier_and_quiet_hour_bonus(self):
        """Award extra bonus points onto standard loyalty.card for Tier & Quiet-Hour multipliers."""
        QuietHour = self.env["retail.loyalty.quiet.hour"].sudo()
        for order in self:
            if order.retail_bonus_processed or not order.partner_id:
                continue
            if order.state not in ("paid", "done", "invoiced") or order.amount_total <= 0:
                continue
            partner = order.partner_id
            if not partner.is_loyalty_member:
                continue

            branch_id = order.config_id.id if order.config_id else False
            quiet_mult = QuietHour.get_active_multiplier(branch_id=branch_id, dt=order.date_order)
            tier_mult = (
                partner.loyalty_tier_id.points_multiplier
                if partner.loyalty_tier_id and partner.loyalty_tier_id.points_multiplier > 1.0
                else 1.0
            )
            extra_mult = max(0.0, (quiet_mult * tier_mult) - 1.0)
            if extra_mult > 0:
                bonus_pts = round(order.amount_total * extra_mult, 2)
                if bonus_pts > 0:
                    partner.award_bonus_points(
                        bonus_pts,
                        description=_("Tier / Quiet-Hour Bonus (%s)", order.name),
                        branch_id=branch_id,
                    )
            order.retail_bonus_processed = True

    @api.model_create_multi
    def create(self, vals_list):
        orders = super().create(vals_list)
        orders._apply_tier_and_quiet_hour_bonus()
        return orders

    def write(self, vals):
        res = super().write(vals)
        if "state" in vals or "partner_id" in vals:
            self._apply_tier_and_quiet_hour_bonus()
        return res

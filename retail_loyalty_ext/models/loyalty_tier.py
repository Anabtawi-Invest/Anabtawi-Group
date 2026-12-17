# -*- coding: utf-8 -*-
from odoo import fields, models


class RetailLoyaltyTier(models.Model):
    _name = "retail.loyalty.tier"
    _description = "Loyalty Membership Tier"
    _order = "min_lifetime_points asc, sequence asc"

    name = fields.Char(string="Tier Name", required=True, translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    min_lifetime_points = fields.Float(
        string="Minimum Lifetime Points",
        required=True,
        default=0.0,
        digits=(16, 2),
    )
    points_multiplier = fields.Float(
        string="Points Multiplier",
        default=1.0,
        required=True,
    )
    color_hex = fields.Char(string="Badge Color (Hex)", default="#CD7F32")
    benefits_summary = fields.Text(string="Benefits", translate=True)
    member_count = fields.Integer(string="Members", compute="_compute_member_count")

    def _compute_member_count(self):
        Partner = self.env["res.partner"].sudo()
        for tier in self:
            tier.member_count = Partner.search_count(
                [("is_loyalty_member", "=", True), ("loyalty_tier_id", "=", tier.id)]
            )


class RetailLoyaltyTierHistory(models.Model):
    _name = "retail.loyalty.tier.history"
    _description = "Membership Tier Change History"
    _order = "change_date desc, id desc"

    partner_id = fields.Many2one("res.partner", string="Member", required=True, ondelete="cascade")
    old_tier_id = fields.Many2one("retail.loyalty.tier", string="Previous Tier")
    new_tier_id = fields.Many2one("retail.loyalty.tier", string="New Tier", required=True)
    lifetime_points_at_change = fields.Float(string="Lifetime Points", digits=(16, 2))
    change_date = fields.Datetime(string="Changed On", default=fields.Datetime.now)

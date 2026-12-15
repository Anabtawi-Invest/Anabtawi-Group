# -*- coding: utf-8 -*-
from odoo import api, fields, models, _


class RetailLoyaltyTier(models.Model):
    _name = "retail.loyalty.tier"
    _description = "Retail Loyalty Membership Tier"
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
    member_count = fields.Integer(
        string="Members",
        compute="_compute_member_count",
    )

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


class ResPartnerTier(models.Model):
    _inherit = "res.partner"

    loyalty_tier_id = fields.Many2one(
        "retail.loyalty.tier",
        string="Membership Tier",
        tracking=True,
        index=True,
    )
    loyalty_tier_history_ids = fields.One2many(
        "retail.loyalty.tier.history",
        "partner_id",
        string="Tier History",
    )

    def action_enroll_loyalty(self, branch_id=False):
        res = super().action_enroll_loyalty(branch_id=branch_id)
        self._evaluate_loyalty_tier()
        return res

    def _on_loyalty_points_changed(self):
        res = super()._on_loyalty_points_changed()
        self._evaluate_loyalty_tier()
        return res

    def _evaluate_loyalty_tier(self):
        """Qualify member based on lifetime-earned points and record tier upgrades."""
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
                partner._on_loyalty_tier_upgraded(old_tier, target_tier)

    def _on_loyalty_tier_upgraded(self, old_tier, new_tier):
        """Hook for marketing automation / notifications on tier change."""
        return True


class PosOrderTier(models.Model):
    _inherit = "pos.order"

    def _get_loyalty_tier_multiplier(self, partner):
        if partner and partner.loyalty_tier_id and partner.loyalty_tier_id.points_multiplier > 0:
            return partner.loyalty_tier_id.points_multiplier
        return super()._get_loyalty_tier_multiplier(partner)


class RewardCatalogTier(models.Model):
    _inherit = "retail.loyalty.reward.catalog"

    eligible_tier_ids = fields.Many2many(
        "retail.loyalty.tier",
        string="Eligible Tiers",
        help="Leave empty to allow all membership tiers.",
    )

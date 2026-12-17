# -*- coding: utf-8 -*-
from odoo import api, fields, models


class LoyaltyProgramExt(models.Model):
    _inherit = "loyalty.program"

    is_default_qr_program = fields.Boolean(
        string="Default QR Registration Program",
        default=False,
        help="New members joining via QR code receive a loyalty card under this program.",
    )


class LoyaltyCardExt(models.Model):
    _inherit = "loyalty.card"

    lifetime_points = fields.Float(
        string="Lifetime Earned Points",
        default=0.0,
        digits=(16, 2),
        help="Tracks cumulative points earned (never reduced by reward redemptions). Used for Tier qualification.",
    )
    loyalty_join_branch_id = fields.Many2one(
        "pos.config",
        string="Registration Branch",
    )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("points", 0.0) > 0 and not vals.get("lifetime_points"):
                vals["lifetime_points"] = vals["points"]
        cards = super().create(vals_list)
        cards.mapped("partner_id")._on_standard_loyalty_changed()
        return cards

    def write(self, vals):
        old_points = {c.id: c.points for c in self} if "points" in vals else {}
        res = super().write(vals)
        if "points" in vals:
            for card in self:
                delta = card.points - old_points.get(card.id, 0.0)
                if delta > 0:
                    # Bypass recursive write trigger by updating lifetime_points separately
                    super(LoyaltyCardExt, card).write(
                        {"lifetime_points": card.lifetime_points + delta}
                    )
            self.mapped("partner_id")._on_standard_loyalty_changed()
        return res

# -*- coding: utf-8 -*-
from odoo import api, fields, models, _


class RetailLoyaltyStampProgram(models.Model):
    _name = "retail.loyalty.stamp.program"
    _description = "Visit & Product Stamp Program"
    _order = "id desc"

    name = fields.Char(string="Program Name", required=True)
    active = fields.Boolean(default=True)
    stamps_required = fields.Integer(
        string="Stamps Required for Reward",
        default=5,
        required=True,
    )
    qualifying_product_ids = fields.Many2many(
        "product.product",
        string="Qualifying Products",
        help="Leave empty to award 1 stamp per qualifying visit regardless of product.",
    )
    reward_product_id = fields.Many2one(
        "product.product",
        string="Free Reward Product",
    )
    reward_description = fields.Char(
        string="Reward Description",
        default="1 Free Qualifying Item",
    )


class RetailLoyaltyStampCard(models.Model):
    _name = "retail.loyalty.stamp.card"
    _description = "Member Stamp Card"
    _order = "write_date desc"

    partner_id = fields.Many2one(
        "res.partner",
        string="Member",
        required=True,
        ondelete="cascade",
        index=True,
    )
    program_id = fields.Many2one(
        "retail.loyalty.stamp.program",
        string="Stamp Program",
        required=True,
        ondelete="cascade",
    )
    stamps_collected = fields.Integer(string="Current Stamps", default=0)
    stamps_required = fields.Integer(
        related="program_id.stamps_required",
        string="Target Stamps",
    )
    completed_cycles = fields.Integer(string="Rewards Earned", default=0)
    progress_percent = fields.Float(
        string="Progress (%)",
        compute="_compute_progress_percent",
    )

    _sql_constraints = [
        (
            "partner_program_uniq",
            "unique(partner_id, program_id)",
            "Each member can have only one active card per stamp program.",
        )
    ]

    @api.depends("stamps_collected", "stamps_required")
    def _compute_progress_percent(self):
        for card in self:
            if card.stamps_required > 0:
                card.progress_percent = min(
                    100.0, round((card.stamps_collected / card.stamps_required) * 100.0, 1)
                )
            else:
                card.progress_percent = 0.0

    def add_stamps(self, count=1):
        for card in self:
            if count <= 0 or card.stamps_required <= 0:
                continue
            total = card.stamps_collected + count
            cycles = total // card.stamps_required
            remainder = total % card.stamps_required
            card.write(
                {
                    "stamps_collected": remainder,
                    "completed_cycles": card.completed_cycles + cycles,
                }
            )

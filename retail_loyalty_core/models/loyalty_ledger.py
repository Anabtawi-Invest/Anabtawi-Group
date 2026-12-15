# -*- coding: utf-8 -*-
from odoo import api, fields, models


class RetailLoyaltyLedger(models.Model):
    _name = "retail.loyalty.ledger"
    _description = "Retail Loyalty Points Ledger"
    _order = "create_date desc, id desc"

    name = fields.Char(
        string="Reference",
        required=True,
        copy=False,
        readonly=True,
        default="New",
    )
    partner_id = fields.Many2one(
        "res.partner",
        string="Member",
        required=True,
        ondelete="cascade",
        index=True,
    )
    member_code = fields.Char(
        related="partner_id.loyalty_member_code",
        string="Membership #",
        store=True,
    )
    transaction_type = fields.Selection(
        [
            ("earn", "Purchase Earn"),
            ("redeem", "Reward Redemption"),
            ("bonus", "Bonus / Quiet-Hour"),
            ("birthday", "Birthday Gift"),
            ("winback", "Win-Back Offer"),
            ("refund", "Refund Reversal"),
            ("adjust", "Manual Adjustment"),
        ],
        string="Type",
        required=True,
        default="earn",
        index=True,
    )
    points = fields.Float(
        string="Points (+/-)",
        required=True,
        digits=(16, 2),
    )
    amount_spent = fields.Float(
        string="Order Amount (JOD)",
        digits=(16, 3),
    )
    branch_id = fields.Many2one(
        "pos.config",
        string="Branch",
        index=True,
    )
    channel = fields.Selection(
        [
            ("pos", "POS Branch"),
            ("online", "Mobile App / Online Store"),
            ("manual", "Backoffice / Automation"),
        ],
        string="Channel",
        compute="_compute_channel",
        store=True,
    )
    pos_order_id = fields.Many2one(
        "pos.order",
        string="POS Order",
        ondelete="set null",
        index=True,
    )
    sale_order_id = fields.Many2one(
        "sale.order",
        string="Online / Sale Order",
        ondelete="set null",
        index=True,
    )
    reward_id = fields.Many2one(
        "retail.loyalty.reward.catalog",
        string="Redeemed Reward",
        ondelete="set null",
    )
    is_quiet_hour = fields.Boolean(string="Quiet-Hour Bonus", default=False)
    description = fields.Char(string="Description")
    user_id = fields.Many2one(
        "res.users",
        string="Processed By",
        default=lambda self: self.env.user,
    )

    @api.depends("pos_order_id", "sale_order_id", "branch_id")
    def _compute_channel(self):
        for rec in self:
            if rec.pos_order_id or rec.branch_id:
                rec.channel = "pos"
            elif rec.sale_order_id:
                rec.channel = "online"
            else:
                rec.channel = "manual"

    @api.model_create_multi
    def create(self, vals_list):
        seq = self.env["ir.sequence"]
        for vals in vals_list:
            if vals.get("name", "New") == "New":
                vals["name"] = seq.next_by_code("retail.loyalty.ledger") or "New"
        return super().create(vals_list)

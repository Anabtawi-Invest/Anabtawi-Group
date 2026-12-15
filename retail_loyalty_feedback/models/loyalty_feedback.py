# -*- coding: utf-8 -*-
from odoo import api, fields, models


class RetailLoyaltyFeedback(models.Model):
    _name = "retail.loyalty.feedback"
    _description = "Retail Loyalty Customer Feedback"
    _order = "create_date desc, id desc"

    partner_id = fields.Many2one(
        "res.partner",
        string="Member",
        required=True,
        ondelete="cascade",
        index=True,
    )
    branch_id = fields.Many2one("pos.config", string="Branch", index=True)
    rating = fields.Integer(string="Rating (1-5)", required=True, default=5)
    comment = fields.Text(string="Customer Comment")
    discovery_source = fields.Selection(
        related="partner_id.loyalty_discovery_source",
        string="Discovery Source",
        store=True,
    )
    needs_attention = fields.Boolean(
        string="Needs Attention",
        compute="_compute_needs_attention",
        store=True,
    )
    state = fields.Selection(
        [
            ("new", "New"),
            ("reviewed", "Reviewed"),
            ("resolved", "Resolved"),
        ],
        string="Follow-Up Status",
        default="new",
    )
    staff_note = fields.Text(string="Manager Resolution Note")

    @api.depends("rating", "state")
    def _compute_needs_attention(self):
        for rec in self:
            rec.needs_attention = bool(rec.rating <= 3 and rec.state != "resolved")

    def action_mark_resolved(self):
        self.write({"state": "resolved"})

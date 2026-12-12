# -*- coding: utf-8 -*-
from odoo import fields, models


class PosAdvanceOrder(models.Model):
    _inherit = "pos.advance.order"

    onsite_service_type = fields.Selection(
        selection=[
            ("on_site", "On Site"),
            ("cutting", "Cutting"),
            ("none", "Pledge"),
        ],
        string="On-Site Service Type",
        help="Cashier choice from the on-site pricing popup.",
    )
    onsite_price_overridden = fields.Boolean(
        string="Manager Price Override",
        default=False,
        help="True when the branch manager authorized a custom price per kilo.",
    )
    onsite_configured_price_per_kilo = fields.Float(
        string="Configured Price Per Kilo",
        digits="Product Price",
    )
    onsite_override_price_per_kilo = fields.Float(
        string="Override Price Per Kilo",
        digits="Product Price",
    )
    onsite_override_manager_id = fields.Many2one(
        "hr.employee",
        string="Override Manager",
    )

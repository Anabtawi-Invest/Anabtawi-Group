# -*- coding: utf-8 -*-
from odoo import fields, models


class PosPayment(models.Model):
    _inherit = "pos.payment"

    customer_id_number = fields.Char(
        string="Customer ID Number",
        related="pos_order_id.customer_id_number",
        store=True,
    )

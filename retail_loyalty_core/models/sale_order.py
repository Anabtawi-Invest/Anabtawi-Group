# -*- coding: utf-8 -*-
from odoo import fields, models, _


class SaleOrder(models.Model):
    _inherit = "sale.order"

    retail_loyalty_processed = fields.Boolean(
        string="Loyalty Processed",
        default=False,
        copy=False,
    )

    def action_confirm(self):
        res = super().action_confirm()
        self._process_retail_online_loyalty()
        return res

    def _process_retail_online_loyalty(self):
        """Stage 2 Mobile App / eCommerce hook: award loyalty points on confirmed online orders."""
        icp = self.env["ir.config_parameter"].sudo()
        points_per_jod = float(icp.get_param("retail_loyalty.points_per_jod", "1.0"))
        Ledger = self.env["retail.loyalty.ledger"].sudo()

        for order in self:
            if order.retail_loyalty_processed or not order.partner_id:
                continue
            partner = order.partner_id
            if not partner.is_loyalty_member:
                continue
            if Ledger.search_count([("sale_order_id", "=", order.id)]):
                order.retail_loyalty_processed = True
                continue

            points_earned = round(max(0.0, order.amount_total) * points_per_jod, 2)
            if points_earned > 0:
                partner.award_loyalty_points(
                    points=points_earned,
                    transaction_type="earn",
                    description=_("Online / App Order %s", order.name),
                    sale_order_id=order.id,
                    amount_spent=order.amount_total,
                )
            order.retail_loyalty_processed = True

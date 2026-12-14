# -*- coding: utf-8 -*-
from odoo import api, fields, models, _


class ProductProduct(models.Model):
    _inherit = 'product.product'

    vendor_bill_history_count = fields.Integer(
        string='Vendor Bills',
        compute='_compute_vendor_bill_history_count',
    )

    def _compute_vendor_bill_history_count(self):
        History = self.env['product.vendor.bill.history']
        grouped = History._read_group(
            [('product_id', 'in', self.ids)],
            ['product_id'],
            ['__count'],
        )
        counts = {product.id: count for product, count in grouped}
        for product in self:
            product.vendor_bill_history_count = counts.get(product.id, 0)

    def action_view_vendor_bill_history(self):
        self.ensure_one()
        action = self.env['ir.actions.actions']._for_xml_id(
            'product_vendor_bill_history.action_product_vendor_bill_history'
        )
        action['domain'] = [('product_id', '=', self.id)]
        action['display_name'] = _('Vendor Bills for %s', self.display_name)
        action['context'] = {
            'default_product_id': self.id,
            'search_default_product_id': self.id,
        }
        return action

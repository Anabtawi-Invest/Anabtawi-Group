# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import AccessError


class ProductProduct(models.Model):
    _inherit = 'product.product'

    vendor_bill_history_count = fields.Integer(
        string='Vendor Bills',
        compute='_compute_vendor_bill_history_count',
    )

    def _check_vendor_bill_history_access(self):
        if not self.env.user.has_group('product_vendor_bill_history.group_product_vendor_bill_history'):
            raise AccessError(_('You are not allowed to open product vendor bill history.'))

    def _compute_vendor_bill_history_count(self):
        if not self.env.su and not self.env.user.has_group(
            'product_vendor_bill_history.group_product_vendor_bill_history'
        ):
            self.vendor_bill_history_count = 0
            return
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
        self._check_vendor_bill_history_access()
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

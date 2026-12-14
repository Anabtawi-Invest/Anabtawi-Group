# -*- coding: utf-8 -*-
from odoo import api, fields, models, _


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    vendor_bill_history_count = fields.Integer(
        string='Vendor Bills',
        compute='_compute_vendor_bill_history_count',
    )

    @api.depends('product_variant_ids')
    def _compute_vendor_bill_history_count(self):
        History = self.env['product.vendor.bill.history']
        templates = self.with_context(active_test=False)
        grouped = History._read_group(
            [('product_tmpl_id', 'in', templates.ids)],
            ['product_tmpl_id'],
            ['__count'],
        )
        counts = {template.id: count for template, count in grouped}
        for template in self:
            template.vendor_bill_history_count = counts.get(template.id, 0)

    def action_view_vendor_bill_history(self):
        self.ensure_one()
        action = self.env['ir.actions.actions']._for_xml_id(
            'product_vendor_bill_history.action_product_vendor_bill_history'
        )
        action['domain'] = [('product_tmpl_id', '=', self.id)]
        action['display_name'] = _('Vendor Bills for %s', self.display_name)
        action['context'] = {
            'default_product_tmpl_id': self.id,
            'search_default_product_tmpl_id': self.id,
        }
        return action

# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import AccessError


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    vendor_bill_history_count = fields.Integer(
        string='Vendor Bills',
        compute='_compute_vendor_bill_history_count',
    )

    def _check_vendor_bill_history_access(self):
        if not self.env.user.has_group('product_vendor_bill_history.group_product_vendor_bill_history'):
            raise AccessError(_('You are not allowed to open product vendor bill history.'))

    @api.depends('product_variant_ids')
    def _compute_vendor_bill_history_count(self):
        if not self.env.su and not self.env.user.has_group(
            'product_vendor_bill_history.group_product_vendor_bill_history'
        ):
            self.vendor_bill_history_count = 0
            return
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
        self._check_vendor_bill_history_access()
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

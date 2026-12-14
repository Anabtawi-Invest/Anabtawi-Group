# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.tools.sql import SQL


class ProductVendorBillHistory(models.Model):
    _name = 'product.vendor.bill.history'
    _description = 'Product Vendor Bill History'
    _auto = False
    _order = 'invoice_date desc, id desc'
    _rec_name = 'move_id'

    product_id = fields.Many2one('product.product', string='Product', readonly=True)
    product_tmpl_id = fields.Many2one('product.template', string='Product Template', readonly=True)
    move_id = fields.Many2one('account.move', string='Bill', readonly=True)
    move_type = fields.Selection(
        [
            ('in_invoice', 'Vendor Bill'),
            ('in_refund', 'Vendor Refund'),
        ],
        string='Document Type',
        readonly=True,
    )
    document_type = fields.Selection(
        [
            ('bill', 'Bill'),
            ('refund', 'Refund'),
        ],
        string='Type',
        readonly=True,
    )
    original_move_id = fields.Many2one('account.move', string='Original Bill', readonly=True)
    purchase_id = fields.Many2one('purchase.order', string='Purchase Order', readonly=True)
    partner_id = fields.Many2one('res.partner', string='Vendor', readonly=True)
    invoice_date = fields.Date(string='Bill Date', readonly=True)
    company_id = fields.Many2one('res.company', string='Company', readonly=True)
    currency_id = fields.Many2one('res.currency', string='Currency', readonly=True)
    company_currency_id = fields.Many2one(
        'res.currency',
        string='Company Currency',
        related='company_id.currency_id',
        readonly=True,
    )
    price_unit = fields.Monetary(
        string='Unit Price',
        currency_field='currency_id',
        readonly=True,
    )
    quantity = fields.Float(string='Quantity', digits='Product Unit', readonly=True)
    product_uom_id = fields.Many2one('uom.uom', string='Unit', readonly=True)
    picking_ids = fields.Many2many(
        'stock.picking',
        string='Receipts',
        compute='_compute_picking_ids',
    )
    landed_cost_amount = fields.Monetary(
        string='Landed Cost',
        currency_field='company_currency_id',
        readonly=True,
    )
    landed_cost_qty = fields.Float(
        string='Landed Cost Quantity',
        digits='Product Unit',
        readonly=True,
    )
    landed_cost_per_unit = fields.Monetary(
        string='Landed Cost / Unit',
        currency_field='company_currency_id',
        compute='_compute_landed_cost_per_unit',
    )
    landed_cost_count = fields.Integer(string='Landed Cost Count', readonly=True)

    @property
    def _table_query(self):
        return SQL("""
            SELECT
                aml.id AS id,
                aml.product_id AS product_id,
                pp.product_tmpl_id AS product_tmpl_id,
                am.id AS move_id,
                am.move_type AS move_type,
                CASE
                    WHEN am.move_type = 'in_refund' THEN 'refund'
                    ELSE 'bill'
                END AS document_type,
                am.reversed_entry_id AS original_move_id,
                pol.order_id AS purchase_id,
                am.partner_id AS partner_id,
                am.invoice_date AS invoice_date,
                am.company_id AS company_id,
                am.currency_id AS currency_id,
                aml.price_unit AS price_unit,
                CASE
                    WHEN am.move_type = 'in_refund' THEN -aml.quantity
                    ELSE aml.quantity
                END AS quantity,
                aml.product_uom_id AS product_uom_id,
                COALESCE(lc.landed_cost_amount, 0.0) AS landed_cost_amount,
                COALESCE(lc.landed_cost_qty, 0.0) AS landed_cost_qty,
                COALESCE(lc.landed_cost_count, 0) AS landed_cost_count
            FROM account_move_line aml
            JOIN account_move am ON am.id = aml.move_id
            JOIN product_product pp ON pp.id = aml.product_id
            LEFT JOIN purchase_order_line pol ON pol.id = aml.purchase_line_id
            LEFT JOIN LATERAL (
                SELECT
                    SUM(sval.additional_landed_cost) AS landed_cost_amount,
                    COUNT(DISTINCT sval.cost_id) AS landed_cost_count,
                    (
                        SELECT COALESCE(SUM(move_qty.qty), 0.0)
                        FROM (
                            SELECT sm2.id, MAX(sval2.quantity) AS qty
                            FROM stock_move sm2
                            JOIN stock_location src2 ON src2.id = sm2.location_id
                            JOIN stock_location dest2 ON dest2.id = sm2.location_dest_id
                            JOIN stock_valuation_adjustment_lines sval2
                                ON sval2.move_id = sm2.id
                               AND sval2.product_id = aml.product_id
                            JOIN stock_landed_cost slc2
                                ON slc2.id = sval2.cost_id
                               AND slc2.state = 'done'
                            WHERE sm2.purchase_line_id = aml.purchase_line_id
                              AND sm2.state = 'done'
                              AND (
                                    (am.move_type = 'in_invoice' AND src2.usage = 'supplier')
                                 OR (am.move_type = 'in_refund' AND dest2.usage = 'supplier')
                              )
                            GROUP BY sm2.id
                        ) move_qty
                    ) AS landed_cost_qty
                FROM stock_move sm
                JOIN stock_location src ON src.id = sm.location_id
                JOIN stock_location dest ON dest.id = sm.location_dest_id
                JOIN stock_valuation_adjustment_lines sval
                    ON sval.move_id = sm.id
                   AND sval.product_id = aml.product_id
                JOIN stock_landed_cost slc
                    ON slc.id = sval.cost_id
                   AND slc.state = 'done'
                WHERE aml.purchase_line_id IS NOT NULL
                  AND sm.purchase_line_id = aml.purchase_line_id
                  AND sm.state = 'done'
                  AND (
                        (am.move_type = 'in_invoice' AND src.usage = 'supplier')
                     OR (am.move_type = 'in_refund' AND dest.usage = 'supplier')
                  )
            ) lc ON TRUE
            WHERE am.state = 'posted'
              AND am.move_type IN ('in_invoice', 'in_refund')
              AND aml.product_id IS NOT NULL
              AND aml.display_type = 'product'
        """)

    @api.depends('landed_cost_amount', 'landed_cost_qty', 'product_id', 'product_uom_id')
    def _compute_landed_cost_per_unit(self):
        for rec in self:
            qty = rec.landed_cost_qty
            if not qty:
                rec.landed_cost_per_unit = 0.0
                continue
            per_unit = rec.landed_cost_amount / qty
            product_uom = rec.product_id.uom_id
            bill_uom = rec.product_uom_id or product_uom
            if product_uom and bill_uom and product_uom != bill_uom:
                per_unit = product_uom._compute_price(per_unit, bill_uom)
            rec.landed_cost_per_unit = per_unit

    def _get_related_stock_moves(self):
        self.ensure_one()
        line = self.env['account.move.line'].browse(self.id)
        if not line.purchase_line_id:
            return self.env['stock.move']
        moves = line.purchase_line_id.move_ids.filtered(lambda m: m.state == 'done')
        if self.move_type == 'in_refund':
            return moves.filtered(lambda m: m.location_dest_id.usage == 'supplier')
        return moves.filtered(lambda m: m.location_id.usage == 'supplier')

    def _get_landed_cost_adjustment_lines(self):
        self.ensure_one()
        moves = self._get_related_stock_moves()
        if not moves:
            return self.env['stock.valuation.adjustment.lines']
        return self.env['stock.valuation.adjustment.lines'].search([
            ('move_id', 'in', moves.ids),
            ('product_id', '=', self.product_id.id),
            ('cost_id.state', '=', 'done'),
        ])

    @api.depends('move_type', 'product_id')
    def _compute_picking_ids(self):
        for rec in self:
            rec.picking_ids = rec._get_related_stock_moves().mapped('picking_id')

    def action_open_bill(self):
        self.ensure_one()
        return self.move_id._get_records_action(name=_('Vendor Bill'))

    def action_open_purchase(self):
        self.ensure_one()
        if not self.purchase_id:
            return False
        return self.purchase_id._get_records_action(name=_('Purchase Order'))

    def action_open_landed_costs(self):
        self.ensure_one()
        lines = self._get_landed_cost_adjustment_lines()
        if not lines:
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': _('Landed Cost'),
                    'message': _('No posted landed cost was added to this product on the receipt of this bill.'),
                    'type': 'warning',
                    'sticky': False,
                },
            }
        return {
            'type': 'ir.actions.act_window',
            'name': _('Landed Cost Details'),
            'res_model': 'stock.valuation.adjustment.lines',
            'view_mode': 'list,form',
            'views': [
                (self.env.ref('product_vendor_bill_history.view_stock_valuation_adjustment_lines_history_list').id, 'list'),
                (False, 'form'),
            ],
            'domain': [('id', 'in', lines.ids)],
            'context': {
                'create': False,
                'edit': False,
                'delete': False,
            },
            'target': 'current',
        }

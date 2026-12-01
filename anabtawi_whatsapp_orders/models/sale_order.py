from odoo import api, fields, models

# Order of the status flow. The branch buttons move an order forward through these.
STATUS_FLOW = ['received', 'accepted', 'preparing', 'ready', 'out_for_delivery', 'delivered']

# Status -> template name sent to the customer (names are placeholders until Meta approves them).
CUSTOMER_TEMPLATES = {
    'received': 'anabtawi_order_confirmation',
    'accepted': 'anabtawi_order_accepted',
    'ready': 'anabtawi_order_ready',
    'out_for_delivery': 'anabtawi_order_out',
    'delivered': 'anabtawi_order_delivered',
}


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    wa_reference = fields.Char(string='WhatsApp Reference', index=True, copy=False)
    wa_message_id = fields.Char(string='WhatsApp Message ID', index=True, copy=False)
    wa_customer_phone = fields.Char(string='Customer WhatsApp')
    wa_latitude = fields.Float(digits=(10, 7))
    wa_longitude = fields.Float(digits=(10, 7))
    branch_id = fields.Many2one('anabtawi.branch', string='Branch', copy=False, check_company=True)
    wa_status = fields.Selection([(s, s.replace('_', ' ').title()) for s in STATUS_FLOW + ['cancelled']],
                                 string='Preparation Status', copy=False, index=True)
    wa_received_at = fields.Datetime(copy=False)
    wa_accepted_at = fields.Datetime(copy=False)
    wa_ready_at = fields.Datetime(copy=False)
    wa_out_at = fields.Datetime(string='Out for Delivery At', copy=False)
    wa_delivered_at = fields.Datetime(copy=False)
    wa_status_log_ids = fields.One2many('anabtawi.order.status.log', 'order_id')
    wa_prep_minutes = fields.Float(string='Preparation (min)', compute='_compute_wa_durations', store=True)
    wa_total_minutes = fields.Float(string='Total Time (min)', compute='_compute_wa_durations', store=True)

    @api.depends('wa_accepted_at', 'wa_ready_at', 'wa_received_at', 'wa_delivered_at')
    def _compute_wa_durations(self):
        for order in self:
            order.wa_prep_minutes = (
                (order.wa_ready_at - order.wa_accepted_at).total_seconds() / 60
                if order.wa_accepted_at and order.wa_ready_at else 0.0)
            order.wa_total_minutes = (
                (order.wa_delivered_at - order.wa_received_at).total_seconds() / 60
                if order.wa_received_at and order.wa_delivered_at else 0.0)

    def action_wa_advance_status(self, new_status, actor=None, source='whatsapp'):
        """Move a WhatsApp order to a new status, log it, and notify the customer.

        Idempotent: a repeated button tap for the same status does nothing.
        """
        self.ensure_one()
        if new_status not in STATUS_FLOW + ['cancelled']:
            return False
        if self.wa_status == new_status:
            return False
        now = fields.Datetime.now()
        stamp = {
            'accepted': 'wa_accepted_at',
            'ready': 'wa_ready_at',
            'out_for_delivery': 'wa_out_at',
            'delivered': 'wa_delivered_at',
        }.get(new_status)
        vals = {'wa_status': new_status}
        if stamp:
            vals[stamp] = now
        self.write(vals)
        self.env['anabtawi.order.status.log'].create({
            'order_id': self.id,
            'status': new_status,
            'timestamp': now,
            'actor': actor,
            'source': source,
        })
        self._wa_notify_customer(new_status)
        return True

    def _wa_notify_customer(self, status):
        template = CUSTOMER_TEMPLATES.get(status)
        if not template or not self.wa_customer_phone or not self.branch_id:
            return
        lang = self.env['ir.config_parameter'].sudo().get_param(
            'anabtawi.wa_template_language', 'ar'
        ) or 'ar'
        self.env['anabtawi.wa.client'].send_template(
            self.branch_id.wa_phone_number_id,
            self.wa_customer_phone,
            template,
            language=lang,
            components=[{
                'type': 'body',
                'parameters': [{'type': 'text', 'text': self.wa_reference or self.name}],
            }],
        )

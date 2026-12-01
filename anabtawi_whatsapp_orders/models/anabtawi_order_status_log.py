from odoo import fields, models


class AnabtawiOrderStatusLog(models.Model):
    _name = 'anabtawi.order.status.log'
    _description = 'WhatsApp Order Status Change'
    _order = 'timestamp, id'

    order_id = fields.Many2one('sale.order', required=True, ondelete='cascade', index=True)
    status = fields.Selection([
        ('received', 'Received'),
        ('accepted', 'Accepted'),
        ('preparing', 'Preparing'),
        ('ready', 'Ready'),
        ('out_for_delivery', 'Out for Delivery'),
        ('delivered', 'Delivered'),
        ('cancelled', 'Cancelled'),
    ], required=True)
    timestamp = fields.Datetime(required=True, default=fields.Datetime.now)
    actor = fields.Char(help='Branch staff member or system that made the change')
    source = fields.Selection([
        ('whatsapp', 'WhatsApp button'),
        ('odoo', 'Odoo user'),
        ('system', 'System'),
    ], default='whatsapp', required=True)

from odoo import fields, models


class HrWorkLocation(models.Model):
    _inherit = "hr.work.location"

    whatsapp_accept_orders = fields.Boolean(
        string="Accept WhatsApp Orders",
        default=True,
        help="Branches need a POS Branch, coordinates and an open POS session to receive WhatsApp orders.",
    )
    whatsapp_delivery_radius_km = fields.Float(
        string="WhatsApp Delivery Radius (km)",
        default=5.0,
        help="Customers farther than this distance are not routed to this branch automatically. 0 means no limit.",
    )

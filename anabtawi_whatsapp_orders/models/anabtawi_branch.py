import math
from datetime import datetime

import pytz

from odoo import api, fields, models

BRANCH_TZ = pytz.timezone('Asia/Amman')


class AnabtawiBranch(models.Model):
    _name = 'anabtawi.branch'
    _description = 'Anabtawi Branch'
    _order = 'name'

    name = fields.Char(required=True)
    code = fields.Char(required=True, help='Short code used in order references, e.g. MAD')
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company, required=True)
    warehouse_id = fields.Many2one('stock.warehouse', required=True, check_company=True)
    latitude = fields.Float(digits=(10, 7))
    longitude = fields.Float(digits=(10, 7))
    delivery_radius_km = fields.Float(string='Delivery Radius (km)', default=5.0)
    opening_hour = fields.Float(string='Opens (Amman time, 24h)', default=9.0)
    closing_hour = fields.Float(string='Closes (Amman time, 24h)', default=23.0)
    accepting_orders = fields.Boolean(string='Accepting WhatsApp Orders', default=True)
    wa_phone_number_id = fields.Char(string='WhatsApp Phone Number ID')
    wa_branch_number = fields.Char(string='Branch WhatsApp Number')

    _code_unique = models.Constraint(
        'unique(code, company_id)',
        'Branch code must be unique per company.',
    )

    @staticmethod
    def _haversine_km(lat1, lng1, lat2, lng2):
        radius = 6371.0
        phi1, phi2 = math.radians(lat1), math.radians(lat2)
        dphi = math.radians(lat2 - lat1)
        dlmb = math.radians(lng2 - lng1)
        a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlmb / 2) ** 2
        return 2 * radius * math.asin(math.sqrt(a))

    def distance_km_to(self, latitude, longitude):
        self.ensure_one()
        return self._haversine_km(self.latitude, self.longitude, latitude, longitude)

    def is_open_now(self, when=None):
        """Check opening hours in Amman local time."""
        self.ensure_one()
        when = when or fields.Datetime.now()
        local = pytz.utc.localize(when).astimezone(BRANCH_TZ) if when.tzinfo is None else when
        hour = local.hour + local.minute / 60.0
        return self.opening_hour <= hour < self.closing_hour

    @api.model
    def find_branches_for_order(self, latitude, longitude, quantities):
        """Return eligible branches sorted nearest first.

        quantities: dict of product.product record -> qty requested.
        A branch is eligible if it is accepting orders, open now, within its
        delivery radius, and has enough stock for every line.
        """
        candidates = []
        for branch in self.search([('accepting_orders', '=', True)]):
            if not (branch.latitude or branch.longitude):
                continue
            distance = branch.distance_km_to(latitude, longitude)
            if distance > branch.delivery_radius_km or not branch.is_open_now():
                continue
            wh_ctx = {'warehouse_id': branch.warehouse_id.id}
            in_stock = all(
                product.with_context(**wh_ctx).qty_available >= qty
                for product, qty in quantities.items()
            )
            if in_stock:
                candidates.append((distance, branch))
        return [branch for _, branch in sorted(candidates, key=lambda c: c[0])]

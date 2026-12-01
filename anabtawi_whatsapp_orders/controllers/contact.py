import re
from urllib.parse import quote

from odoo import http
from odoo.http import request

CONTACT_PATH = '/anabtawi/whatsapp/contact'
VCARD_PATH = '/anabtawi/whatsapp/contact.vcf'
QR_CHAT_PATH = '/anabtawi/whatsapp/qr'
QR_CONTACT_PATH = '/anabtawi/whatsapp/qr-contact'
BARCODE_ROUTE = '/report/barcode/'


def _qr_redirect(value):
    """Redirect to Odoo's built-in QR image for the given value."""
    return request.redirect(f'{BARCODE_ROUTE}?barcode_type=QR&value={quote(value, safe="")}&width=400&height=400')


def _vcard_text(number):
    return (
        'BEGIN:VCARD\n'
        'VERSION:3.0\n'
        'FN:Anabtawi Sweets\n'
        'ORG:Anabtawi Sweets\n'
        f'TEL;TYPE=CELL:+{number}\n'
        'END:VCARD'
    )


def _customer_number():
    """Return the configured number as digits only, or '' if not set."""
    raw = request.env['ir.config_parameter'].sudo().get_param('anabtawi.customer_wa_number', '')
    return re.sub(r'\D', '', raw or '')


class AnabtawiWhatsAppContact(http.Controller):

    @http.route(CONTACT_PATH, type='http', auth='public', website=True, sitemap=False)
    def contact_page(self, **kw):
        number = _customer_number()
        page_url = request.httprequest.url_root.rstrip('/') + CONTACT_PATH
        return request.render('anabtawi_whatsapp_orders.contact_page', {
            'number': number,
            'business_name': 'Anabtawi Sweets',
            'chat_url': f'https://wa.me/{number}?text=Hi%2C%20I%27d%20like%20to%20order' if number else '',
            'vcard_path': VCARD_PATH,
            'qr_src': f'/report/barcode/?barcode_type=QR&value={page_url}&width=300&height=300',
        })

    @http.route(QR_CHAT_PATH, type='http', auth='user', sitemap=False)
    def qr_chat(self, **kw):
        """QR image that opens the WhatsApp chat directly when scanned."""
        number = _customer_number()
        if not number:
            return request.make_response('Customer WhatsApp number is not set', status=404)
        return _qr_redirect(f'https://wa.me/{number}')

    @http.route(QR_CONTACT_PATH, type='http', auth='user', sitemap=False)
    def qr_contact(self, **kw):
        """QR image that offers to save the contact when scanned (no chat opens)."""
        number = _customer_number()
        if not number:
            return request.make_response('Customer WhatsApp number is not set', status=404)
        return _qr_redirect(_vcard_text(number))

    @http.route(VCARD_PATH, type='http', auth='public', sitemap=False)
    def vcard(self, **kw):
        number = _customer_number()
        if not number:
            return request.make_response('Not configured', status=404)
        body = (
            'BEGIN:VCARD\r\n'
            'VERSION:3.0\r\n'
            'FN:Anabtawi Sweets\r\n'
            'ORG:Anabtawi Sweets\r\n'
            f'TEL;TYPE=CELL:+{number}\r\n'
            'END:VCARD\r\n'
        )
        return request.make_response(body, headers=[
            ('Content-Type', 'text/vcard; charset=utf-8'),
            ('Content-Disposition', 'attachment; filename="anabtawi-sweets.vcf"'),
        ])

import hashlib
import hmac
import json
import logging

from odoo import http
from odoo.http import request

_logger = logging.getLogger(__name__)

WEBHOOK_PATH = '/anabtawi/whatsapp/webhook'


class AnabtawiWhatsAppWebhook(http.Controller):

    @http.route(WEBHOOK_PATH, type='http', auth='public', methods=['GET'], csrf=False)
    def verify(self, **kw):
        """Meta's one-time verification handshake."""
        param = request.env['ir.config_parameter'].sudo()
        expected = param.get_param('anabtawi.wa_verify_token')
        if kw.get('hub.mode') == 'subscribe' and expected and kw.get('hub.verify_token') == expected:
            return request.make_response(kw.get('hub.challenge', ''))
        return request.make_response('forbidden', status=403)

    @http.route(WEBHOOK_PATH, type='http', auth='public', methods=['POST'], csrf=False)
    def receive(self, **kw):
        raw = request.httprequest.get_data()
        if not self._signature_ok(raw):
            return request.make_response('invalid signature', status=403)
        try:
            payload = json.loads(raw.decode('utf-8'))
        except ValueError:
            return request.make_response('bad json', status=400)

        for entry in payload.get('entry', []):
            for change in entry.get('changes', []):
                value = change.get('value', {})
                phone_number_id = value.get('metadata', {}).get('phone_number_id')
                for message in value.get('messages', []):
                    self._handle_message(phone_number_id, message)
        # Meta expects a fast 200; processing errors are logged, not retried by Meta.
        return request.make_response('ok')

    def _signature_ok(self, raw):
        secret = request.env['ir.config_parameter'].sudo().get_param('anabtawi.wa_app_secret')
        if not secret:
            _logger.error('anabtawi.wa_app_secret is not set; rejecting webhook')
            return False
        header = request.httprequest.headers.get('X-Hub-Signature-256', '')
        digest = 'sha256=' + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
        return hmac.compare_digest(header, digest)

    def _handle_message(self, phone_number_id, message):
        env = request.env(su=True)
        message_id = message.get('id')
        if message_id and env['sale.order'].search_count([('wa_message_id', '=', message_id)]):
            return  # duplicate delivery from Meta

        branch = env['anabtawi.branch'].search([('wa_phone_number_id', '=', phone_number_id)], limit=1)

        if message.get('type') == 'interactive':
            reply = message.get('interactive', {}).get('button_reply', {})
            self._handle_branch_button(env, branch, message, reply.get('id', ''))
            return

        # TODO: customer ordering conversation (location pin, branch choice, cart).
        # Decisions still open: cart input format, payment method, delivery owner.
        _logger.info('Unhandled WhatsApp message type %s from %s', message.get('type'), message.get('from'))

    def _handle_branch_button(self, env, branch, message, button_id):
        """Button ids look like 'status|<status>|<order id>', set when the order alert is sent."""
        parts = button_id.split('|')
        if len(parts) != 3 or parts[0] != 'status' or not branch:
            return
        _, status, order_id_str = parts
        try:
            order_id = int(order_id_str)
        except (TypeError, ValueError):
            _logger.warning('Invalid order id in WhatsApp button payload: %r', order_id_str)
            return
        order = env['sale.order'].browse(order_id).exists()
        if not order or order.branch_id != branch:
            _logger.warning('Branch %s tried to update order %s it does not own', branch.code, order_id)
            return
        order.action_wa_advance_status(
            status,
            actor=message.get('from'),
            source='whatsapp',
        )

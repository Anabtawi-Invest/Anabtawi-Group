import logging

import requests

from odoo import api, models

_logger = logging.getLogger(__name__)

GRAPH_TIMEOUT = 10


class AnabtawiWaClient(models.AbstractModel):
    """Thin wrapper around the WhatsApp Cloud API /messages endpoint.

    Credentials are read from system parameters, not hard-coded:
      anabtawi.wa_access_token   (permanent system-user token)
      anabtawi.wa_graph_version  (e.g. v21.0; check Meta's current version)
    """
    _name = 'anabtawi.wa.client'
    _description = 'WhatsApp Cloud API client'

    @api.model
    def _graph_url(self, phone_number_id):
        version = self.env['ir.config_parameter'].sudo().get_param(
            'anabtawi.wa_graph_version', 'v21.0')
        return f'https://graph.facebook.com/{version}/{phone_number_id}/messages'

    @api.model
    def _headers(self):
        token = self.env['ir.config_parameter'].sudo().get_param('anabtawi.wa_access_token')
        return {'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'}

    @api.model
    def _post(self, phone_number_id, payload):
        if not phone_number_id:
            _logger.warning('WhatsApp send skipped: branch has no phone number id')
            return False
        try:
            response = requests.post(
                self._graph_url(phone_number_id),
                json=payload, headers=self._headers(), timeout=GRAPH_TIMEOUT)
            response.raise_for_status()
            return response.json()
        except requests.RequestException:
            _logger.exception('WhatsApp send failed for payload type %s', payload.get('type'))
            return False

    @api.model
    def send_text(self, phone_number_id, to, body):
        """Free-form text. Only valid inside the customer's 24-hour service window."""
        return self._post(phone_number_id, {
            'messaging_product': 'whatsapp',
            'to': to,
            'type': 'text',
            'text': {'body': body},
        })

    @api.model
    def send_template(self, phone_number_id, to, name, language='en', components=None):
        """Approved template. Required for business-initiated messages."""
        template = {'name': name, 'language': {'code': language}}
        if components:
            template['components'] = components
        return self._post(phone_number_id, {
            'messaging_product': 'whatsapp',
            'to': to,
            'type': 'template',
            'template': template,
        })

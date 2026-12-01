from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    anabtawi_customer_wa_number = fields.Char(
        string='Customer WhatsApp Number',
        config_parameter='anabtawi.customer_wa_number',
        help='Number customers message, in international format without + or spaces, e.g. 9627XXXXXXXX.',
    )
    anabtawi_wa_verify_token = fields.Char(
        string='Webhook Verify Token',
        config_parameter='anabtawi.wa_verify_token',
        help='Any random string. Enter the same value in Meta\'s webhook setup.',
    )
    anabtawi_wa_app_secret = fields.Char(
        string='Meta App Secret',
        config_parameter='anabtawi.wa_app_secret',
        password=True,
        help='Used to verify that webhook requests really come from Meta.',
    )
    anabtawi_wa_access_token = fields.Char(
        string='System User Access Token',
        config_parameter='anabtawi.wa_access_token',
        password=True,
        help='Permanent system-user token used to send WhatsApp messages.',
    )
    anabtawi_wa_graph_version = fields.Char(
        string='Graph API Version',
        config_parameter='anabtawi.wa_graph_version',
        default='v21.0',
        help='Check Meta\'s current Graph API version before going live.',
    )

# -*- coding: utf-8 -*-
from odoo import models, fields


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    google_places_api_key = fields.Char(
        string='مفتاح Google Places API Key',
        config_parameter='anabtawi.google_places_api_key',
        help='مفتاح Google Cloud Console لجلب التقييمات الحية للفروع عبر Places API'
    )
    google_enable_mock_mode = fields.Boolean(
        string='تفعيل وضع المحاكاة التجريبي (Demo Mock Mode)',
        config_parameter='anabtawi.google_enable_mock_mode',
        default=True,
        help='يتيح تجربة النظام دون الحاجة لمفتاح جوجل الفعلي عبر بيانات وتحديثات تجريبية ذكية'
    )

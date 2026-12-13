# -*- coding: utf-8 -*-
from odoo import models, fields, _


class AnabtawiGoogleReplyTemplate(models.Model):
    _name = 'anabtawi.google.reply.template'
    _description = 'قالب رد جاهز على تقييمات Google'
    _order = 'sequence, name'

    name = fields.Char(string='عنوان القالب', required=True)
    sequence = fields.Integer(string='الترتيب', default=10)
    target_sentiment = fields.Selection([
        ('positive', 'للتقييمات الإيجابية (4 - 5 نجوم)'),
        ('neutral', 'للتقييمات المحايدة (3 نجوم)'),
        ('negative', 'للشكاوى والملاحظات السلبية (1 - 2 نجوم)'),
        ('all', 'قالب عام لكافة التقييمات'),
    ], string='فئة الاستخدام', default='positive', required=True)
    template_body = fields.Text(
        string='نص الرد المقترح',
        required=True,
        help='يمكنك استخدام المتغيرات مثل: {customer_name} لاسم العميل، و {branch_name} لاسم الفرع.'
    )
    active = fields.Boolean(string='نشط', default=True)

# -*- coding: utf-8 -*-
from odoo import models, fields, api, _
from odoo.exceptions import UserError


class AnabtawiGoogleReplyWizard(models.TransientModel):
    _name = 'anabtawi.google.reply.wizard'
    _description = 'معالج كتابة الرد على تقييم Google'

    review_id = fields.Many2one('anabtawi.google.review', string='التقييم المستهدف', required=True)
    author_name = fields.Char(related='review_id.author_name', string='اسم العميل')
    branch_id = fields.Many2one(related='review_id.branch_id', string='الفرع')
    rating = fields.Integer(related='review_id.rating', string='التقييم')
    rating_display = fields.Char(related='review_id.rating_display', string='النجوم')
    review_text = fields.Text(related='review_id.review_text', string='نص رأي العميل')

    template_id = fields.Many2one('anabtawi.google.reply.template', string='اختيار قالب رد جاهز')
    reply_text = fields.Text(string='نص الرد الرسمي المطلوب نشره', required=True)

    @api.onchange('template_id')
    def _onchange_template_id(self):
        if self.template_id and self.template_id.template_body:
            body = self.template_id.template_body
            customer_name = self.author_name or 'عميلنا العزيز'
            branch_name = self.branch_id.name or 'حلويات عنبتاوي'
            
            # Smart substitutions
            body = body.replace('{customer_name}', customer_name)
            body = body.replace('{branch_name}', branch_name)
            self.reply_text = body

    def action_submit_reply(self):
        self.ensure_one()
        if not self.reply_text or not self.reply_text.strip():
            raise UserError(_('يرجى كتابة نص الرد قبل الإرسال.'))

        review = self.review_id
        review.write({
            'reply_text': self.reply_text.strip(),
            'reply_date': fields.Datetime.now(),
            'reply_user_id': self.env.user.id,
            'state': 'replied',
        })

        review.message_post(
            body=f"💬 <strong>تم نشر الرد الرسمي من الإدارة:</strong><br><p style='padding:8px;background:#f0fdf4;border-right:3px solid #16a34a;border-radius:4px;'>\"{self.reply_text}\"</p>",
            subtype_xmlid='mail.mt_comment'
        )

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('تم تسجيل الرد'),
                'message': _('تم حفظ ونشر الرد الرسمي على تقييم %s بنجاح.') % review.author_name,
                'type': 'success',
            }
        }

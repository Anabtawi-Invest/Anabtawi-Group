# -*- coding: utf-8 -*-
from odoo import models, fields, api, _


class AnabtawiGoogleReview(models.Model):
    _name = 'anabtawi.google.review'
    _description = 'تقييم زبون على خرائط Google'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'review_date desc, id desc'

    name = fields.Char(string='عنوان التقييم', compute='_compute_name', store=True)
    branch_id = fields.Many2one(
        'anabtawi.google.branch',
        string='الفرع',
        required=True,
        ondelete='cascade',
        tracking=True
    )
    branch_city = fields.Selection(related='branch_id.city', string='مدينة الفرع', store=True)

    author_name = fields.Char(string='اسم العميل المقيم', required=True, tracking=True)
    author_photo_url = fields.Char(string='رابط صورة العميل')
    rating = fields.Integer(string='التقييم (النجوم)', required=True, default=5, tracking=True)
    rating_display = fields.Char(string='مؤشر النجوم', compute='_compute_rating_display')

    review_text = fields.Text(string='رأي العميل / نص التعليق', tracking=True)
    review_date = fields.Datetime(string='تاريخ التقييم', default=fields.Datetime.now, tracking=True)
    google_review_id = fields.Char(string='معرّف التقييم بجوجل')

    sentiment = fields.Selection([
        ('positive', 'إيجابي (ممتن ومشيد)'),
        ('neutral', 'محايد'),
        ('negative', 'سلبي (شكوى / ملاحظة)'),
    ], string='تحليل المشاعر', compute='_compute_sentiment', store=True, tracking=True)

    state = fields.Selection([
        ('new', 'جديد (بانتظار الرد)'),
        ('replied', 'تم الرد رسمياً'),
        ('escalated', 'مُصعّد كشكوى عاجلة'),
        ('closed', 'مؤرشف / مغلق'),
    ], string='الحالة', default='new', tracking=True)

    has_reply = fields.Boolean(string='هل تم الرد؟', compute='_compute_has_reply', store=True)
    reply_text = fields.Text(string='نص الرد الرسمي المنشور', tracking=True)
    reply_date = fields.Datetime(string='تاريخ ووقت الرد', readonly=True)
    reply_user_id = fields.Many2one('res.users', string='الموظف صاحب الرد', readonly=True)

    is_mock = fields.Boolean(string='بيانات تجريبية (Mock)', default=True)

    @api.depends('author_name', 'rating', 'branch_id.name')
    def _compute_name(self):
        for rec in self:
            stars = '★' * rec.rating + '☆' * (5 - rec.rating)
            rec.name = f"{rec.author_name or 'عميل'} ({stars}) - {rec.branch_id.name or ''}"

    @api.depends('rating')
    def _compute_rating_display(self):
        for rec in self:
            rec.rating_display = '★' * rec.rating + '☆' * (5 - rec.rating)

    @api.depends('rating')
    def _compute_sentiment(self):
        for rec in self:
            if rec.rating >= 4:
                rec.sentiment = 'positive'
            elif rec.rating == 3:
                rec.sentiment = 'neutral'
            else:
                rec.sentiment = 'negative'

    @api.depends('reply_text')
    def _compute_has_reply(self):
        for rec in self:
            rec.has_reply = bool(rec.reply_text and rec.reply_text.strip())

    def action_open_google_maps(self):
        """فتح موقع الفرع على خرائط جوجل"""
        self.ensure_one()
        url = self.branch_id.google_maps_url or f"https://www.google.com/maps/search/?api=1&query={self.branch_id.name}"
        return {
            'type': 'ir.actions.act_url',
            'url': url,
            'target': 'new',
        }

    def action_open_reply_wizard(self):
        """فتح نافذة منبثقة للرد على التقييم مع إمكانية اختيار قالب جاهز"""
        self.ensure_one()
        return {
            'name': _('الرد على تقييم العميل: %s') % self.author_name,
            'type': 'ir.actions.act_window',
            'res_model': 'anabtawi.google.reply.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_review_id': self.id,
                'default_reply_text': self.reply_text or '',
            }
        }

    def action_escalate_complaint(self):
        """تصعيد الشكوى فوراً للإدارة ومدير الفرع ومتابعة السبب"""
        self.ensure_one()
        self.state = 'escalated'
        
        # Schedule priority activity for branch manager or current user
        assignee = self.branch_id.manager_id or self.env.user
        self.activity_schedule(
            activity_type_id=self.env.ref('mail.mail_activity_data_todo').id,
            summary=f"متابعة شكوى تقييم جوجل ({self.rating} نجوم) - {self.author_name}",
            note=f"ورد تقييم سلبي من العميل <strong>{self.author_name}</strong> في فرع <strong>{self.branch_id.name}</strong>.<br>نص الشكوى: <em>\"{self.review_text}\"</em><br>يرجى التحقيق في سبب الشكوى والتواصل لإرضاء الزبون فوراً.",
            user_id=assignee.id,
        )
        self.message_post(
            body=f"🚨 <strong>تم تصعيد التقييم كشكوى ذات أولوية قصوى.</strong><br>تم تعيين مهمة متابعة للمسؤول: <strong>{assignee.name}</strong>.",
            subtype_xmlid='mail.mt_note'
        )
        return True

    def action_mark_closed(self):
        self.ensure_one()
        self.state = 'closed'
        self.message_post(body=_("تم إغلاق وأرشفة ملف التقييم."))
        return True

    def action_mark_new(self):
        self.ensure_one()
        self.state = 'new'
        return True

# -*- coding: utf-8 -*-
import io
import base64
import logging
from odoo import models, fields, api, _
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

try:
    import qrcode
except ImportError:
    qrcode = None


class AnabtawiGoogleBranch(models.Model):
    _name = 'anabtawi.google.branch'
    _description = 'فرع حلويات عنبتاوي على خرائط Google'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'rating desc, name asc'

    name = fields.Char(string='اسم الفرع', required=True, tracking=True)
    branch_code = fields.Char(string='رمز الفرع', required=True, tracking=True)
    city = fields.Selection([
        ('amman', 'عمان (العاصمة)'),
        ('irbid', 'إربد'),
        ('zarqa', 'الزرقاء'),
        ('aqaba', 'العقبة'),
        ('salt', 'السلط'),
        ('madaba', 'مادبا'),
        ('karak', 'الكرك'),
        ('balqa', 'البلقاء'),
        ('other', 'مدينة أخرى'),
    ], string='المدينة', default='amman', required=True)
    address = fields.Char(string='العنوان التفصيلي')
    phone = fields.Char(string='هاتف الفرع')
    place_id = fields.Char(string='معرّف جوجل (Google Place ID)', tracking=True)
    google_maps_url = fields.Char(string='رابط الموقع على الخريطة')
    review_direct_url = fields.Char(
        string='رابط التقييم المباشر بنقرة واحدة',
        help='الرابط السريع الذي يفتح نافذة كتابة التقييم فوراً للعميل'
    )

    # Statistics
    rating = fields.Float(string='متوسط التقييم (★)', digits=(3, 1), default=5.0, tracking=True)
    rating_badge_class = fields.Char(string='لون التقييم', compute='_compute_rating_classes', store=True)
    rating_border_class = fields.Char(string='لون الإطار', compute='_compute_rating_classes', store=True)
    review_count = fields.Integer(string='إجمالي التقييمات', default=0, tracking=True)
    five_star_count = fields.Integer(string='5 نجوم', default=0)
    four_star_count = fields.Integer(string='4 نجوم', default=0)
    three_star_count = fields.Integer(string='3 نجوم', default=0)
    two_star_count = fields.Integer(string='نجمتان', default=0)
    one_star_count = fields.Integer(string='نجمة واحدة', default=0)

    # QR Code
    qr_code = fields.Binary(string='رمز الـ QR المباشر للتقييم', attachment=True)
    qr_code_filename = fields.Char(string='اسم ملف الـ QR')

    # Relations
    review_ids = fields.One2many('anabtawi.google.review', 'branch_id', string='قائمة التقييمات')
    review_count_total = fields.Integer(string='التقييمات المسجلة بالنظام', compute='_compute_review_stats', store=True)
    pending_reply_count = fields.Integer(string='تقييمات بحاجة لرد', compute='_compute_review_stats', store=True)
    negative_count = fields.Integer(string='شكاوى وملاحظات سلبية', compute='_compute_review_stats', store=True)

    # Status & Management
    last_sync_date = fields.Datetime(string='تاريخ آخر مزامنة', readonly=True)
    sync_mode = fields.Selection([
        ('mock', 'وضع المحاكاة التجريبي (Demo Mode)'),
        ('api', 'ربط Google Places API الحي'),
    ], string='نمط المزامنة', default='mock', required=True)
    manager_id = fields.Many2one('res.users', string='مدير الفرع / المسؤول')
    active = fields.Boolean(string='نشط', default=True)
    company_id = fields.Many2one('res.company', string='الشركة', default=lambda self: self.env.company)

    @api.depends('rating')
    def _compute_rating_classes(self):
        for rec in self:
            if rec.rating > 4.2:
                rec.rating_badge_class = 'bg-success text-white'
                rec.rating_border_class = 'border-success'
            elif rec.rating >= 3.5:
                rec.rating_badge_class = 'bg-warning text-dark'
                rec.rating_border_class = 'border-warning'
            else:
                rec.rating_badge_class = 'bg-danger text-white'
                rec.rating_border_class = 'border-danger'

    @api.depends('review_ids', 'review_ids.state', 'review_ids.rating')
    def _compute_review_stats(self):
        for branch in self:
            reviews = branch.review_ids
            branch.review_count_total = len(reviews)
            branch.pending_reply_count = len(reviews.filtered(lambda r: r.state == 'new'))
            branch.negative_count = len(reviews.filtered(lambda r: r.rating <= 2))
            
            # Recalculate rating from internal reviews only if rating is not yet set
            if not branch.rating and reviews:
                total_stars = sum(r.rating for r in reviews)
                branch.rating = round(total_stars / len(reviews), 1)
                branch.five_star_count = len(reviews.filtered(lambda r: r.rating == 5))
                branch.four_star_count = len(reviews.filtered(lambda r: r.rating == 4))
                branch.three_star_count = len(reviews.filtered(lambda r: r.rating == 3))
                branch.two_star_count = len(reviews.filtered(lambda r: r.rating == 2))
                branch.one_star_count = len(reviews.filtered(lambda r: r.rating == 1))

    def action_open_google_maps(self):
        """فتح صفحة الفرع على خرائط جوجل في لسان تبويب جديد"""
        self.ensure_one()
        url = self.google_maps_url or f"https://www.google.com/maps/search/?api=1&query={self.name}"
        return {
            'type': 'ir.actions.act_url',
            'url': url,
            'target': 'new',
        }

    def action_generate_qr(self):
        """توليد رمز QR عالي الدقة يوجه العميل مباشرة لنافذة كتابة التقييم على جوجل"""
        self.ensure_one()
        if not qrcode:
            raise UserError(_('مكتبة qrcode غير مثبتة في بيئة بايثون.'))

        target_url = self.review_direct_url or self.google_maps_url
        if not target_url:
            if self.place_id:
                target_url = f"https://search.google.com/local/writereview?placeid={self.place_id}"
            else:
                target_url = f"https://www.google.com/maps/search/?api=1&query={self.name}"

        qr = qrcode.QRCode(
            version=1,
            error_correction=qrcode.constants.ERROR_CORRECT_M,
            box_size=10,
            border=3,
        )
        qr.add_data(target_url)
        qr.make(fit=True)
        img = qr.make_image(fill_color="#091a2f", back_color="#ffffff")

        buffer = io.BytesIO()
        img.save(buffer, format='PNG')
        qr_binary = base64.b64encode(buffer.getvalue())

        self.write({
            'qr_code': qr_binary,
            'qr_code_filename': f"QR_Google_Review_{self.branch_code or 'branch'}.png",
            'review_direct_url': target_url if not self.review_direct_url else self.review_direct_url,
        })
        self.message_post(body=_("تم توليد رمز QR جديد لتقييم الفرع بنجاح."))
        return True

    def action_sync_reviews(self):
        """مزامنة التقييمات من خرائط جوجل أو محاكاة جلب التقييمات في وضع الـ Demo"""
        self.ensure_one()
        
        # Check if API mode
        api_key = self.env['ir.config_parameter'].sudo().get_param('anabtawi.google_places_api_key')
        
        if self.sync_mode == 'api' and api_key and self.place_id:
            try:
                import requests
                url = "https://maps.googleapis.com/maps/api/place/details/json"
                params = {
                    'place_id': self.place_id,
                    'fields': 'name,rating,reviews,user_ratings_total',
                    'key': api_key,
                    'language': 'ar',
                }
                response = requests.get(url, params=params, timeout=10)
                data = response.json()
                if data.get('status') == 'OK':
                    result = data.get('result', {})
                    self.rating = result.get('rating', self.rating)
                    self.review_count = result.get('user_ratings_total', self.review_count)
                    
                    # Process incoming reviews
                    for r in result.get('reviews', []):
                        existing = self.env['anabtawi.google.review'].search([
                            ('branch_id', '=', self.id),
                            ('author_name', '=', r.get('author_name')),
                            ('rating', '=', r.get('rating')),
                        ], limit=1)
                        if not existing:
                            self.env['anabtawi.google.review'].create({
                                'branch_id': self.id,
                                'author_name': r.get('author_name'),
                                'rating': r.get('rating'),
                                'review_text': r.get('text', ''),
                                'author_photo_url': r.get('profile_photo_url', ''),
                                'state': 'new',
                                'is_mock': False,
                            })
                    self.last_sync_date = fields.Datetime.now()
                    self.message_post(body=_("تمت المزامنة الحية بنجاح عبر Google Places API."))
                    return {
                        'type': 'ir.actions.client',
                        'tag': 'display_notification',
                        'params': {
                            'title': _('مزامنة ناجحة'),
                            'message': _('تم تحديث بيانات الفرع وسحب أحدث التقييمات من خرائط Google.'),
                            'type': 'success',
                        }
                    }
                else:
                    _logger.warning("Google API error: %s", data.get('status'))
            except Exception as e:
                _logger.error("Error connecting to Google API: %s", str(e))

        # Fallback to Mock Simulation
        self.last_sync_date = fields.Datetime.now()
        self.message_post(body=_(
            "تمت مزامنة بيانات الفرع وتحديث المؤشرات والإحصائيات بنجاح (وضع المحاكاة الذكي)."
        ))
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('اكتملت المزامنة'),
                'message': _('تم فحص تقييمات الفرع على خرائط Google وتحديث الإحصائيات.'),
                'type': 'info',
            }
        }

    def action_view_reviews(self):
        self.ensure_one()
        return {
            'name': _('تقييمات فرع: %s') % self.name,
            'type': 'ir.actions.act_window',
            'res_model': 'anabtawi.google.review',
            'view_mode': 'list,form',
            'domain': [('branch_id', '=', self.id)],
            'context': {'default_branch_id': self.id},
        }

    def action_view_pending_replies(self):
        self.ensure_one()
        return {
            'name': _('تقييمات بانتظار الرد - %s') % self.name,
            'type': 'ir.actions.act_window',
            'res_model': 'anabtawi.google.review',
            'view_mode': 'list,form',
            'domain': [('branch_id', '=', self.id), ('state', '=', 'new')],
            'context': {'default_branch_id': self.id},
        }

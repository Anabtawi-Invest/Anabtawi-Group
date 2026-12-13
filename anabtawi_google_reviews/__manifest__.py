# -*- coding: utf-8 -*-
{
    'name': 'Anabtawi Google Maps Reviews & Ratings Hub | إدارة تقييمات خرائط جوجل لفروع عنبتاوي',
    'version': '19.0.1.0.0',
    'category': 'Marketing/Social Marketing',
    'summary': 'لوحة تحكم مركزية لسحب ومراقبة تقييمات خرائط Google، الرد على آراء الزبائن، وإدارة سمعة الفروع',
    'description': """
Anabtawi Google Maps Reviews & Ratings Hub
===========================================
موديول متقدم ومخصص لمجموعة حلويات عنبتاوي لإدارة ومراقبة تقييمات الفروع على خرائط جوجل في مكان واحد:
- لوحة تحكم ذكية لكافة فروع المملكة ومتابعة مؤشر النجوم (4.8+).
- سحب تقييمات وتعليقات العملاء آلياً عبر Google Places API مع وضع محاكاة تجريبي (Mock Mode).
- تحليل المشاعر التلقائي (إيجابي / محايد / سلبي وشكاوى).
- الرد المباشر على التقييمات باستخدام قوالب ردود معتمدة وذكية.
- تصعيد التقييمات السلبية بنقرة واحدة كمهام عاجلة وتذاكر متابعة للإدارة ومديري الفروع.
- توليد رموز QR ديناميكية عالية الدقة لكل فرع لطباعتها على الفواتير وطاولات الضيافة.
    """,
    'author': 'Anabtawi Group ERP Team',
    'website': 'https://anabtawisweets.com',
    'license': 'OPL-1',
    'depends': ['base', 'mail'],
    'data': [
        'security/ir.model.access.csv',
        'data/reply_templates_data.xml',
        'wizard/reply_wizard_views.xml',
        'views/google_review_views.xml',
        'views/google_branch_views.xml',
        'views/google_reply_template_views.xml',
        'views/res_config_settings_views.xml',
        'views/menu_views.xml',
    ],
    'installable': True,
    'application': True,
    'auto_install': False,
}

{
    'name': 'Anabtawi WhatsApp Orders',
    'version': '19.0.1.0.0',
    'category': 'Sales/Point of Sale',
    'summary': 'WhatsApp ordering per branch, branch status buttons, and preparation-time tracking',
    'depends': ['sale_management', 'stock', 'website'],
    'data': [
        'security/ir.model.access.csv',
        'views/contact_page.xml',
        'views/res_config_settings_views.xml',
        'views/anabtawi_branch_views.xml',
        'views/sale_order_views.xml',
    ],
    'license': 'LGPL-3',
    'installable': True,
    'application': False,
}

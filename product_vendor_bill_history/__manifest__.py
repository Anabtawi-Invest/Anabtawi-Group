# -*- coding: utf-8 -*-
{
    'name': 'Product Vendor Bill History',
    'version': '19.0.1.0.0',
    'summary': 'Product smart button for posted vendor bills, refunds, purchase orders, and receipt landed costs',
    'category': 'Purchases',
    'author': 'Anabtawi Group',
    'license': 'LGPL-3',
    'depends': [
        'purchase_stock',
        'stock_landed_costs',
        'account',
    ],
    'data': [
        'security/ir.model.access.csv',
        'security/security.xml',
        'views/product_vendor_bill_history_views.xml',
        'views/product_views.xml',
    ],
    'installable': True,
    'application': False,
}

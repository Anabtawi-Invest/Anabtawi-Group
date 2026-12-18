# -*- coding: utf-8 -*-
{
    'name': 'Historical Time-Off Reconciliation',
    'version': '19.0.1.2.6',
    'category': 'Human Resources/Time Off',
    'summary': 'Rebuild Extra/PTO/Annual balances historically; corrective allocations only; never touch payslips.',
    'author': 'Anabtawi Group',
    'license': 'LGPL-3',
    'depends': [
        'hr',
        'hr_holidays',
        'hr_payroll',
        'payroll_fix_recon',
    ],
    'external_dependencies': {
        'python': ['openpyxl'],
    },
    'data': [
        'security/htor_security.xml',
        'security/ir.model.access.csv',
        'views/htor_run_views.xml',
        'views/htor_exception_review_views.xml',
        'views/htor_menus.xml',
    ],
    'demo': [],
    'installable': True,
    'application': True,
    'auto_install': False,
}

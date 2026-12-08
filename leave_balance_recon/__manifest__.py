# -*- coding: utf-8 -*-
{
    'name': 'Leave Balance Recon',
    'version': '19.0.1.0.0',
    'category': 'Human Resources/Time Off',
    'summary': 'Reconcile Annual Leave from Excel opening balances vs accrual and create correction allocations.',
    'author': 'Anabtawi Group',
    'license': 'LGPL-3',
    'depends': [
        'hr_holidays',
        'hr_contract',
        'hr_payroll',
        'payroll_fix_recon',
    ],
    'external_dependencies': {
        'python': ['openpyxl'],
    },
    'data': [
        'security/ir.model.access.csv',
        'views/leave_balance_recon_views.xml',
    ],
    'installable': True,
    'application': False,
    'auto_install': False,
}

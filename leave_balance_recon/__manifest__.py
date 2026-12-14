# -*- coding: utf-8 -*-
{
    'name': 'Leave Balance Recon',
    'version': '19.0.1.2.7',
    'category': 'Human Resources/Time Off',
    'summary': 'Reconcile Annual/Extra/PTO openings, replay Aug–Nov lateness cash, create allocations or next-payslip Other Input.',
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
        'security/ir.model.access.csv',
        'views/leave_balance_recon_views.xml',
        'views/leave_balance_sheet_audit_views.xml',
        'report/audit_adjustment_report.xml',
        'data/leave_balance_sheet_audit_cron.xml',
    ],
    'installable': True,
    'application': False,
    'auto_install': False,
}

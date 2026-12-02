{
    'name': 'Payroll Extra Hours Provision',
    'version': '19.0.1.0.0',
    'category': 'Human Resources/Payroll',
    'summary': 'Monthly Extra Hours OT provision journals and per-employee tracking.',
    'author': 'Anabtawi Group',
    'license': 'OPL-1',
    'depends': [
        'payroll_fix_recon',
        'account',
    ],
    'data': [
        'security/ir.model.access.csv',
        'views/res_config_settings_views.xml',
        'views/pfr_extra_hours_provision_views.xml',
        'views/hr_payslip_views.xml',
        'views/hr_employee_views.xml',
    ],
    'installable': True,
    'application': False,
    'auto_install': False,
}

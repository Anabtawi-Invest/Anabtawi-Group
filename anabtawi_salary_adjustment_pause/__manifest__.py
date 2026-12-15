# -*- coding: utf-8 -*-
{
    "name": "Anabtawi Salary Adjustment Pause",
    "summary": "Pause a salary adjustment until a chosen resume month, then continue with the same remaining balance",
    "version": "19.0.1.6.0",
    "category": "Human Resources/Payroll",
    "author": "Anabtawi",
    "license": "LGPL-3",
    "depends": [
        "hr_payroll",
    ],
    "post_init_hook": "post_init_hook",
    "data": [
        "security/salary_adjustment_pause_security.xml",
        "security/ir.model.access.csv",
        "wizard/salary_attachment_pause_wizard_views.xml",
        "views/hr_salary_attachment_views.xml",
    ],
    "installable": True,
    "application": False,
}

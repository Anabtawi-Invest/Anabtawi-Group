# -*- coding: utf-8 -*-
{
    "name": "Anabtawi Employee Company Loan",
    "summary": "Employee company loan via Approvals; creates Salary Adjustment on final approve",
    "version": "19.0.1.1.0",
    "category": "Human Resources/Approvals",
    "author": "Anabtawi",
    "license": "LGPL-3",
    "depends": [
        "approvals",
        "hr",
        "hr_payroll",
        "anabtawi_employee_profile",
    ],
    "post_init_hook": "post_init_hook",
    "data": [
        "data/approval_category_data.xml",
        "data/rename_company_loan.xml",
        "views/approval_category_views.xml",
        "views/approval_request_views.xml",
        "views/hr_employee_views.xml",
    ],
    "installable": True,
    "application": False,
}

# -*- coding: utf-8 -*-
{
    "name": "Anabtawi Documents HR Structure",
    "summary": (
        "Per-company Documents workspaces; HR dept tree; payslips → employee Payroll; "
        "auto-retarget File Centralization (Projects/Fleet/…)"
    ),
    "version": "19.0.1.2.0",
    "category": "Human Resources/Documents",
    "author": "Anabtawi Group",
    "license": "LGPL-3",
    "depends": [
        "hr",
        "hr_payroll",
        "documents",
        "documents_hr",
        "documents_hr_payroll",
        "hr_health_insurance",
    ],
    "data": [],
    "post_init_hook": "post_init_hook",
    "installable": True,
    "application": False,
}

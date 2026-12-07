# -*- coding: utf-8 -*-
{
    "name": "Compliance Documents - Employee Documents",
    "summary": (
        "Two-way link between the employee profile Documents tab and the "
        "Compliance register, with reminders and escalation for employee documents"
    ),
    "version": "19.0.1.0.0",
    "category": "Human Resources",
    "author": "Anabtawi Group",
    "license": "LGPL-3",
    "depends": [
        "anabtawi_compliance_documents",
        "hr_health_insurance",
        "hr_enhancement",
    ],
    "data": [
        "security/security.xml",
        "security/ir.model.access.csv",
        "views/compliance_document_views.xml",
        "views/compliance_document_type_views.xml",
        "views/hr_employee_views.xml",
        "views/res_config_settings_views.xml",
        "views/menus.xml",
    ],
    "post_init_hook": "post_init_hook",
    "installable": True,
    "auto_install": False,
}

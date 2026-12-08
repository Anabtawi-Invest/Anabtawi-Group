# -*- coding: utf-8 -*-
{
    "name": "Employees Messages",
    "summary": "Employees message HR via Discuss channels; HR replies in Discuss",
    "version": "19.0.1.0.0",
    "category": "Human Resources",
    "author": "Anabtawi",
    "license": "LGPL-3",
    "depends": [
        "hr",
        "mail",
    ],
    "data": [
        "security/employee_message_security.xml",
        "security/ir.model.access.csv",
        "views/hr_employee_message_category_views.xml",
        "views/hr_employee_message_views.xml",
        "views/menus.xml",
        "data/hr_employee_message_category_data.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "anabtawi_employee_messages/static/src/core/public_web/**/*",
        ],
        "mail.assets_public": [
            "anabtawi_employee_messages/static/src/core/public_web/**/*",
        ],
    },
    "installable": True,
    "application": False,
    "post_init_hook": "post_init_hook",
}

# -*- coding: utf-8 -*-
{
    "name": "Compliance Documents",
    "summary": (
        "Central register of licences, certificates, permits and contracts with "
        "expiry reminders, escalation and a status dashboard"
    ),
    "version": "19.0.1.0.0",
    "category": "Productivity/Documents",
    "author": "Anabtawi Group",
    "license": "LGPL-3",
    "depends": [
        "mail",
        "hr",
        "documents",
        "fleet",
    ],
    "data": [
        "security/security.xml",
        "security/ir.model.access.csv",
        "data/compliance_document_type_data.xml",
        "data/ir_cron.xml",
        "views/compliance_document_type_views.xml",
        "views/compliance_document_views.xml",
        "views/res_config_settings_views.xml",
        "views/fleet_vehicle_views.xml",
        "views/menus.xml",
    ],
    "installable": True,
    "application": True,
}

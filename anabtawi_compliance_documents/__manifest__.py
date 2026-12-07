# -*- coding: utf-8 -*-
{
    "name": "Compliance Documents",
    "summary": (
        "Central register of licences, certificates, permits and contracts with "
        "expiry reminders, escalation and a status dashboard"
    ),
    "version": "19.0.1.3.0",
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
        "views/compliance_dashboard_views.xml",
        "wizard/compliance_document_import_views.xml",
        "views/menus.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "anabtawi_compliance_documents/static/src/dashboard/compliance_dashboard.scss",
            "anabtawi_compliance_documents/static/src/dashboard/compliance_dashboard.js",
            "anabtawi_compliance_documents/static/src/dashboard/compliance_dashboard.xml",
        ],
    },
    "installable": True,
    "application": True,
}

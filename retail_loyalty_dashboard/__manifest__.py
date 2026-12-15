# -*- coding: utf-8 -*-
{
    "name": "Retail Loyalty Management Dashboard",
    "version": "19.0.1.0.0",
    "category": "Sales/Point of Sale",
    "summary": "Full-detail executive loyalty dashboard: KPIs, point liability, 22-branch + Online App breakdown, member vs non-member ROI, tiers, campaigns & feedback",
    "author": "Retail Solutions",
    "license": "LGPL-3",
    "depends": [
        "retail_loyalty_core",
        "retail_loyalty_tiers",
        "retail_loyalty_marketing",
        "retail_loyalty_feedback",
        "web",
    ],
    "data": [
        "security/ir.model.access.csv",
        "views/loyalty_dashboard_views.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "retail_loyalty_dashboard/static/src/scss/loyalty_dashboard.scss",
            "retail_loyalty_dashboard/static/src/js/loyalty_dashboard.js",
            "retail_loyalty_dashboard/static/src/xml/loyalty_dashboard.xml",
        ],
    },
    "installable": True,
    "application": False,
    "auto_install": False,
}

# -*- coding: utf-8 -*-
{
    "name": "Analytic Cost Center Tree",
    "version": "19.0.1.0.2",
    "category": "Accounting/Reporting",
    "summary": "Expandable tree of analytic plans and cost centers with debit, credit, and balance.",
    "description": """
Read-only Accounting report.

Choose a company and open the analytic plan tree down to each cost center.
Parent rows show the sum of the cost centers under them. Figures come from
posted journal items, using the analytic distribution percentage.
""",
    "author": "Anabtawi Group",
    "license": "LGPL-3",
    "depends": ["account", "analytic"],
    "data": [
        "views/analytic_structure_menus.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "analytic_cost_center_tree/static/src/scss/analytic_tree.scss",
            "analytic_cost_center_tree/static/src/js/analytic_tree.js",
            "analytic_cost_center_tree/static/src/xml/analytic_tree.xml",
        ],
    },
    "installable": True,
    "application": False,
    "auto_install": False,
}

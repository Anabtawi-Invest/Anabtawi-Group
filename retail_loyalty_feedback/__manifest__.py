# -*- coding: utf-8 -*-
{
    "name": "Retail Loyalty Customer Feedback",
    "version": "19.0.1.0.0",
    "category": "Sales/Point of Sale",
    "summary": "Customer ratings, branch comments, discovery sources, and low-rating attention alerts",
    "author": "Retail Solutions",
    "license": "LGPL-3",
    "depends": [
        "retail_loyalty_core",
    ],
    "data": [
        "security/ir.model.access.csv",
        "views/loyalty_feedback_views.xml",
    ],
    "installable": True,
    "application": False,
    "auto_install": False,
}

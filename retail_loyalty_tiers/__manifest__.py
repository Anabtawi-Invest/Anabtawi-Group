# -*- coding: utf-8 -*-
{
    "name": "Retail Loyalty Tiers",
    "version": "19.0.1.0.0",
    "category": "Sales/Point of Sale",
    "summary": "Bronze, Silver, Gold, and Platinum membership levels based on lifetime-earned points",
    "author": "Retail Solutions",
    "license": "LGPL-3",
    "depends": [
        "retail_loyalty_core",
    ],
    "data": [
        "security/ir.model.access.csv",
        "data/tier_defaults.xml",
        "views/loyalty_tier_views.xml",
    ],
    "installable": True,
    "application": False,
    "auto_install": False,
}

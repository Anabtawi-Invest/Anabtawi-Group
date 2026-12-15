# -*- coding: utf-8 -*-
{
    "name": "Retail Loyalty Digital Wallet",
    "version": "19.0.1.0.0",
    "category": "Sales/Point of Sale",
    "summary": "Apple Wallet (.pkpass) and Google Wallet digital loyalty card integration with live point updates",
    "author": "Retail Solutions",
    "license": "LGPL-3",
    "depends": [
        "retail_loyalty_core",
        "retail_loyalty_tiers",
    ],
    "data": [
        "security/ir.model.access.csv",
        "views/wallet_views.xml",
    ],
    "installable": True,
    "application": False,
    "auto_install": False,
}

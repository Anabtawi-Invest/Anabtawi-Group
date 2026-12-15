# -*- coding: utf-8 -*-
{
    "name": "Retail Loyalty Marketing Automation",
    "version": "19.0.1.0.0",
    "category": "Marketing",
    "summary": "Automated birthday rewards, 30-day inactivity win-back campaigns, welcome & tier-upgrade messages",
    "author": "Retail Solutions",
    "license": "LGPL-3",
    "depends": [
        "retail_loyalty_core",
        "retail_loyalty_tiers",
        "mail",
    ],
    "data": [
        "security/ir.model.access.csv",
        "data/cron_data.xml",
        "views/loyalty_campaign_views.xml",
    ],
    "installable": True,
    "application": False,
    "auto_install": False,
}

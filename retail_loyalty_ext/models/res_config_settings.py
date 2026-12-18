# -*- coding: utf-8 -*-
from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    retail_point_jod_value = fields.Float(
        string="Financial Value per Point (JOD)",
        config_parameter="retail_loyalty.point_jod_value",
        default=0.01,
    )
    retail_inactivity_days = fields.Integer(
        string="Inactivity Threshold (Days)",
        config_parameter="retail_loyalty.inactivity_days",
        default=30,
    )

    # Digital Card Design
    retail_card_brand_title = fields.Char(
        string="Card Brand Title",
        config_parameter="retail_loyalty.card_brand_title",
        default="Retail Loyalty",
    )
    retail_card_tagline = fields.Char(
        string="Card Tagline",
        config_parameter="retail_loyalty.card_tagline",
        default="One Card · Every Branch · Earn Sweet Rewards",
    )
    retail_card_primary_color = fields.Char(
        string="Card Primary Color",
        config_parameter="retail_loyalty.card_primary_color",
        default="#2b1033",
    )
    retail_card_secondary_color = fields.Char(
        string="Card Secondary Color",
        config_parameter="retail_loyalty.card_secondary_color",
        default="#6a2875",
    )
    retail_card_accent_color = fields.Char(
        string="Card Accent Color",
        config_parameter="retail_loyalty.card_accent_color",
        default="#b07d3c",
    )
    retail_card_show_logo = fields.Boolean(
        string="Show Company Logo on Digital Card",
        config_parameter="retail_loyalty.card_show_logo",
        default=True,
    )
    retail_card_use_tier_color = fields.Boolean(
        string="Use Member Tier Color on Card",
        config_parameter="retail_loyalty.card_use_tier_color",
        default=False,
    )

    # Apple & Google Wallet
    retail_apple_team_id = fields.Char(string="Apple Team ID", config_parameter="retail_wallet.apple_team_id")
    retail_apple_pass_type_id = fields.Char(string="Apple Pass Type ID", config_parameter="retail_wallet.apple_pass_type_id")
    retail_apple_cert_path = fields.Char(string="Apple Pass Cert (.pem) Path", config_parameter="retail_wallet.apple_cert_path")
    retail_apple_key_path = fields.Char(string="Apple Pass Key (.pem) Path", config_parameter="retail_wallet.apple_key_path")
    retail_google_issuer_id = fields.Char(string="Google Wallet Issuer ID", config_parameter="retail_wallet.google_issuer_id")
    retail_google_class_id = fields.Char(
        string="Google Wallet Class ID",
        config_parameter="retail_wallet.google_class_id",
        default="retail_loyalty_class",
    )
    retail_google_sa_json_path = fields.Char(string="Google Service Account JSON Path", config_parameter="retail_wallet.google_sa_json_path")

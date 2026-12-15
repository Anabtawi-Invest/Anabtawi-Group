# -*- coding: utf-8 -*-
from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    retail_points_per_jod = fields.Float(
        string="Points Earned per 1 JOD",
        config_parameter="retail_loyalty.points_per_jod",
        default=1.0,
    )
    retail_point_jod_value = fields.Float(
        string="Financial Value per Point (JOD)",
        config_parameter="retail_loyalty.point_jod_value",
        default=0.01,
        help="Used for calculating outstanding loyalty point liability in the Management Dashboard.",
    )
    retail_calc_basis = fields.Selection(
        [
            ("after_discount", "After Discounts (Final Total)"),
            ("before_discount", "Before Discounts (Subtotal)"),
        ],
        string="Points Calculation Basis",
        config_parameter="retail_loyalty.calc_basis",
        default="after_discount",
    )
    retail_reverse_on_refund = fields.Boolean(
        string="Reverse Points on POS Refund",
        config_parameter="retail_loyalty.reverse_on_refund",
        default=True,
    )
    retail_inactivity_days = fields.Integer(
        string="Inactivity Threshold (Days)",
        config_parameter="retail_loyalty.inactivity_days",
        default=30,
    )

    # Digital Card Design Customization
    retail_card_brand_title = fields.Char(
        string="Card Brand Title",
        config_parameter="retail_loyalty.card_brand_title",
        default="Retail Loyalty",
    )
    retail_card_tagline = fields.Char(
        string="Card Footer Tagline",
        config_parameter="retail_loyalty.card_tagline",
        default="One Card · Every Branch · Earn Sweet Rewards",
    )
    retail_card_primary_color = fields.Char(
        string="Card Primary Color (Hex)",
        config_parameter="retail_loyalty.card_primary_color",
        default="#2b1033",
    )
    retail_card_secondary_color = fields.Char(
        string="Card Secondary Color (Hex)",
        config_parameter="retail_loyalty.card_secondary_color",
        default="#6a2875",
    )
    retail_card_accent_color = fields.Char(
        string="Card Accent Color (Hex)",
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

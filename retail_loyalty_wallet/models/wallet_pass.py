# -*- coding: utf-8 -*-
import json
import logging
import uuid
from odoo import api, fields, models

_logger = logging.getLogger(__name__)


class RetailWalletPass(models.Model):
    _name = "retail.wallet.pass"
    _description = "Customer Digital Wallet Pass"
    _order = "last_synced_at desc, id desc"

    partner_id = fields.Many2one(
        "res.partner",
        string="Member",
        required=True,
        ondelete="cascade",
        index=True,
    )
    platform = fields.Selection(
        [
            ("apple", "Apple Wallet"),
            ("google", "Google Wallet"),
        ],
        string="Platform",
        required=True,
    )
    serial_number = fields.Char(string="Pass Serial / Object ID", required=True, index=True)
    auth_token = fields.Char(string="Pass Auth Token", default=lambda self: uuid.uuid4().hex)
    device_library_id = fields.Char(string="Apple Device Library ID")
    push_token = fields.Char(string="Push Token")
    last_synced_at = fields.Datetime(string="Last Synced", default=fields.Datetime.now)
    needs_sync = fields.Boolean(string="Pending Push Update", default=False)

    _sql_constraints = [
        (
            "partner_platform_uniq",
            "unique(partner_id, platform)",
            "Only one wallet pass record per platform per member.",
        )
    ]

    def build_apple_pass_payload(self):
        """Construct the standard Apple Wallet pass.json dictionary for a loyalty member."""
        self.ensure_one()
        partner = self.partner_id
        icp = self.env["ir.config_parameter"].sudo()
        base_url = icp.get_param("web.base.url", "")
        tier_name = partner.loyalty_tier_id.name if partner.loyalty_tier_id else "Member"

        brand_title = icp.get_param("retail_loyalty.card_brand_title", "Retail Loyalty")
        primary_hex = icp.get_param("retail_loyalty.card_primary_color", "#4B1D52").lstrip("#")
        try:
            r, g, b = int(primary_hex[0:2], 16), int(primary_hex[2:4], 16), int(primary_hex[4:6], 16)
            bg_rgb = f"rgb({r}, {g}, {b})"
        except Exception:
            bg_rgb = "rgb(75, 29, 82)"

        return {
            "formatVersion": 1,
            "passTypeIdentifier": icp.get_param("retail_wallet.apple_pass_type_id", "pass.com.retail.loyalty"),
            "teamIdentifier": icp.get_param("retail_wallet.apple_team_id", "TEAMID0000"),
            "serialNumber": self.serial_number,
            "organizationName": brand_title,
            "description": f"{brand_title} Card",
            "logoText": brand_title,
            "foregroundColor": "rgb(255, 255, 255)",
            "backgroundColor": bg_rgb,
            "labelColor": "rgb(245, 210, 140)",
            "webServiceURL": f"{base_url}/wallet",
            "authenticationToken": self.auth_token,
            "barcode": {
                "message": partner.loyalty_member_code or partner.loyalty_qr_token,
                "format": "PKBarcodeFormatQR",
                "messageEncoding": "iso-8859-1",
                "altText": partner.loyalty_member_code,
            },
            "storeCard": {
                "headerFields": [
                    {"key": "tier", "label": "LEVEL", "value": tier_name},
                ],
                "primaryFields": [
                    {
                        "key": "points",
                        "label": "AVAILABLE POINTS",
                        "value": int(partner.loyalty_points_balance),
                    }
                ],
                "secondaryFields": [
                    {"key": "name", "label": "MEMBER", "value": partner.name},
                    {"key": "id", "label": "CARD #", "value": partner.loyalty_member_code or ""},
                ],
                "auxiliaryFields": [
                    {
                        "key": "lifetime",
                        "label": "LIFETIME PTS",
                        "value": int(partner.loyalty_lifetime_points),
                    }
                ],
            },
        }

    def build_google_wallet_object(self):
        """Construct the Google Wallet LoyaltyObject payload."""
        self.ensure_one()
        partner = self.partner_id
        icp = self.env["ir.config_parameter"].sudo()
        issuer_id = icp.get_param("retail_wallet.google_issuer_id", "ISSUER_ID")
        class_id = icp.get_param("retail_wallet.google_class_id", "retail_loyalty_class")
        tier_name = partner.loyalty_tier_id.name if partner.loyalty_tier_id else "Member"

        return {
            "id": f"{issuer_id}.{self.serial_number}",
            "classId": f"{issuer_id}.{class_id}",
            "state": "ACTIVE",
            "accountId": partner.loyalty_member_code,
            "accountName": partner.name,
            "loyaltyPoints": {
                "label": "Points",
                "balance": {"int": int(partner.loyalty_points_balance)},
            },
            "secondaryLoyaltyPoints": {
                "label": "Tier",
                "balance": {"string": tier_name},
            },
            "barcode": {
                "type": "QR_CODE",
                "value": partner.loyalty_member_code or partner.loyalty_qr_token,
                "alternateText": partner.loyalty_member_code,
            },
        }


class ResPartnerWallet(models.Model):
    _inherit = "res.partner"

    wallet_pass_ids = fields.One2many("retail.wallet.pass", "partner_id", string="Wallet Passes")

    def _on_loyalty_points_changed(self):
        res = super()._on_loyalty_points_changed()
        self._mark_wallet_passes_for_sync()
        return res

    def _on_loyalty_tier_upgraded(self, old_tier, new_tier):
        res = super()._on_loyalty_tier_upgraded(old_tier, new_tier)
        self._mark_wallet_passes_for_sync()
        return res

    def _mark_wallet_passes_for_sync(self):
        Pass = self.env["retail.wallet.pass"].sudo()
        passes = Pass.search([("partner_id", "in", self.ids)])
        if passes:
            passes.write({"needs_sync": True})


class ResConfigSettingsWallet(models.TransientModel):
    _inherit = "res.config.settings"

    retail_apple_team_id = fields.Char(
        string="Apple Team ID",
        config_parameter="retail_wallet.apple_team_id",
    )
    retail_apple_pass_type_id = fields.Char(
        string="Apple Pass Type ID",
        config_parameter="retail_wallet.apple_pass_type_id",
    )
    retail_apple_cert_path = fields.Char(
        string="Apple Pass Cert (.pem) Path",
        config_parameter="retail_wallet.apple_cert_path",
    )
    retail_apple_key_path = fields.Char(
        string="Apple Pass Key (.pem) Path",
        config_parameter="retail_wallet.apple_key_path",
    )
    retail_google_issuer_id = fields.Char(
        string="Google Wallet Issuer ID",
        config_parameter="retail_wallet.google_issuer_id",
    )
    retail_google_class_id = fields.Char(
        string="Google Wallet Class ID",
        config_parameter="retail_wallet.google_class_id",
        default="retail_loyalty_class",
    )
    retail_google_sa_json_path = fields.Char(
        string="Google Service Account JSON Path",
        config_parameter="retail_wallet.google_sa_json_path",
    )

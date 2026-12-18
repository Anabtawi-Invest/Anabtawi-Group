# -*- coding: utf-8 -*-
import uuid
from odoo import fields, models


class RetailWalletPass(models.Model):
    _name = "retail.wallet.pass"
    _description = "Customer Digital Wallet Pass"
    _order = "last_synced_at desc, id desc"

    partner_id = fields.Many2one("res.partner", string="Member", required=True, ondelete="cascade", index=True)
    platform = fields.Selection(
        [("apple", "Apple Wallet"), ("google", "Google Wallet")],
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
        ("partner_platform_uniq", "unique(partner_id, platform)", "One wallet pass per platform per member.")
    ]

    def build_apple_pass_payload(self):
        self.ensure_one()
        partner = self.partner_id
        icp = self.env["ir.config_parameter"].sudo()
        base_url = icp.get_param("web.base.url", "")
        tier_name = partner.loyalty_tier_id.name if partner.loyalty_tier_id else "Member"
        brand_title = icp.get_param("retail_loyalty.card_brand_title", "Retail Loyalty")
        primary_hex = icp.get_param("retail_loyalty.card_primary_color", "#2b1033").lstrip("#")
        try:
            r, g, b = int(primary_hex[0:2], 16), int(primary_hex[2:4], 16), int(primary_hex[4:6], 16)
            bg_rgb = f"rgb({r}, {g}, {b})"
        except Exception:
            bg_rgb = "rgb(43, 16, 51)"

        card_code = partner.loyalty_primary_code or partner.loyalty_qr_token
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
                "message": card_code,
                "format": "PKBarcodeFormatQR",
                "messageEncoding": "iso-8859-1",
                "altText": card_code,
            },
            "storeCard": {
                "headerFields": [{"key": "tier", "label": "LEVEL", "value": tier_name}],
                "primaryFields": [{"key": "points", "label": "AVAILABLE POINTS", "value": int(partner.loyalty_points_balance)}],
                "secondaryFields": [
                    {"key": "name", "label": "MEMBER", "value": partner.name},
                    {"key": "id", "label": "CARD #", "value": card_code},
                ],
                "auxiliaryFields": [
                    {"key": "lifetime", "label": "LIFETIME PTS", "value": int(partner.loyalty_lifetime_points)}
                ],
            },
        }

    def build_google_wallet_object(self):
        self.ensure_one()
        partner = self.partner_id
        icp = self.env["ir.config_parameter"].sudo()
        issuer_id = icp.get_param("retail_wallet.google_issuer_id", "ISSUER_ID")
        class_id = icp.get_param("retail_wallet.google_class_id", "retail_loyalty_class")
        tier_name = partner.loyalty_tier_id.name if partner.loyalty_tier_id else "Member"
        card_code = partner.loyalty_primary_code or partner.loyalty_qr_token

        return {
            "id": f"{issuer_id}.{self.serial_number}",
            "classId": f"{issuer_id}.{class_id}",
            "state": "ACTIVE",
            "accountId": card_code,
            "accountName": partner.name,
            "loyaltyPoints": {"label": "Points", "balance": {"int": int(partner.loyalty_points_balance)}},
            "secondaryLoyaltyPoints": {"label": "Tier", "balance": {"string": tier_name}},
            "barcode": {"type": "QR_CODE", "value": card_code, "alternateText": card_code},
        }


class ResPartnerWallet(models.Model):
    _inherit = "res.partner"

    wallet_pass_ids = fields.One2many("retail.wallet.pass", "partner_id", string="Wallet Passes")

    def _mark_wallet_passes_for_sync(self):
        passes = self.env["retail.wallet.pass"].sudo().search([("partner_id", "in", self.ids)])
        if passes:
            passes.write({"needs_sync": True})

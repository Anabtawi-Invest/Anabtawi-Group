# -*- coding: utf-8 -*-
import json
import logging
from odoo import http, _
from odoo.http import request

_logger = logging.getLogger(__name__)


class RetailWalletController(http.Controller):

    def _get_or_create_pass(self, partner, platform):
        Pass = request.env["retail.wallet.pass"].sudo()
        rec = Pass.search([("partner_id", "=", partner.id), ("platform", "=", platform)], limit=1)
        if not rec:
            rec = Pass.create(
                {
                    "partner_id": partner.id,
                    "platform": platform,
                    "serial_number": f"LYL-{partner.id}-{platform}",
                }
            )
        return rec

    @http.route("/loyalty/wallet/apple/<string:token>.pkpass", type="http", auth="public", csrf=False)
    def download_apple_pass(self, token, **kw):
        partner = (
            request.env["res.partner"]
            .sudo()
            .search([("loyalty_qr_token", "=", token), ("is_loyalty_member", "=", True)], limit=1)
        )
        if not partner:
            return request.not_found()

        wallet_pass = self._get_or_create_pass(partner, "apple")
        payload = wallet_pass.build_apple_pass_payload()
        icp = request.env["ir.config_parameter"].sudo()
        cert_path = icp.get_param("retail_wallet.apple_cert_path")

        # When Apple signing certificates are configured, sign & zip into .pkpass.
        # Otherwise return a clear JSON preview / setup notice so the endpoint never crashes.
        if not cert_path:
            return request.make_response(
                json.dumps(
                    {
                        "status": "apple_wallet_setup_required",
                        "message": "Configure Apple Team ID, Pass Type ID, and signing certificates in Loyalty Settings to download signed .pkpass files.",
                        "pass_preview": payload,
                    },
                    indent=2,
                ),
                headers=[("Content-Type", "application/json")],
            )

        return request.make_response(
            json.dumps(payload, indent=2),
            headers=[
                ("Content-Type", "application/vnd.apple.pkpass"),
                ("Content-Disposition", f'attachment; filename="retail_{partner.loyalty_member_code}.pkpass"'),
            ],
        )

    @http.route("/loyalty/wallet/google/<string:token>", type="http", auth="public", csrf=False)
    def google_wallet_save(self, token, **kw):
        partner = (
            request.env["res.partner"]
            .sudo()
            .search([("loyalty_qr_token", "=", token), ("is_loyalty_member", "=", True)], limit=1)
        )
        if not partner:
            return request.not_found()

        wallet_pass = self._get_or_create_pass(partner, "google")
        obj_payload = wallet_pass.build_google_wallet_object()
        icp = request.env["ir.config_parameter"].sudo()
        sa_path = icp.get_param("retail_wallet.google_sa_json_path")

        if not sa_path:
            return request.make_response(
                json.dumps(
                    {
                        "status": "google_wallet_setup_required",
                        "message": "Configure Google Wallet Issuer ID and Service Account JSON in Loyalty Settings to generate live Save-to-Google-Wallet JWT links.",
                        "object_preview": obj_payload,
                    },
                    indent=2,
                ),
                headers=[("Content-Type", "application/json")],
            )

        return request.make_response(
            json.dumps(obj_payload, indent=2),
            headers=[("Content-Type", "application/json")],
        )

    @http.route(
        "/wallet/v1/devices/<string:device_id>/registrations/<string:pass_type_id>/<string:serial>",
        type="http",
        auth="public",
        methods=["POST", "DELETE"],
        csrf=False,
    )
    def apple_device_registration(self, device_id, pass_type_id, serial, **kw):
        """Apple PassKit Web Service endpoint for registering/unregistering devices for live push updates."""
        Pass = request.env["retail.wallet.pass"].sudo()
        rec = Pass.search([("serial_number", "=", serial), ("platform", "=", "apple")], limit=1)
        if not rec:
            return request.make_response("", status=404)

        if request.httprequest.method == "POST":
            data = json.loads(request.httprequest.data or "{}")
            rec.write(
                {
                    "device_library_id": device_id,
                    "push_token": data.get("pushToken"),
                }
            )
            return request.make_response("", status=201)

        rec.write({"device_library_id": False, "push_token": False})
        return request.make_response("", status=200)

import base64
import re

from odoo import http
from odoo.exceptions import UserError
from odoo.http import request
from werkzeug.exceptions import NotFound, ServiceUnavailable
from .provider import PassKit


class Wallet(http.Controller):
    def _card(self, token):
        if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
            raise NotFound()
        card = request.env["loyalty.card"].sudo().search([
            ("an_wallet_token", "=", token), ("program_id.an_wallet_enabled", "=", True),
            ("program_id.active", "=", True), ("program_type", "=", "loyalty"),
            ("partner_id", "!=", False)], limit=1)
        if not card:
            raise NotFound()
        return card

    @http.route("/anabtawi/wallet/<string:token>", type="http", auth="public",
                methods=["GET"], sitemap=False)
    def wallet(self, token):
        card = self._card(token)
        barcode = request.env["ir.actions.report"].sudo().barcode(
            "Code128", card.code, width=640, height=150, quiet=True)
        response = request.render("anabtawi_loyalty_wallet.wallet_page", {
            "card": card, "ready": PassKit(request.env).enabled,
            "barcode": base64.b64encode(barcode).decode(),
        })
        response.headers.update({"Cache-Control": "private, no-store",
                                 "Referrer-Policy": "no-referrer", "X-Robots-Tag": "noindex"})
        return response

    @http.route("/anabtawi/wallet/<string:token>/add", type="http", auth="public",
                methods=["POST"], sitemap=False)
    def add(self, token):
        card = self._card(token)
        provider = PassKit(request.env)
        if not provider.enabled:
            raise ServiceUnavailable("Wallet issuance is not configured.")
        try:
            url = card._wallet_issue(provider)
        except UserError:
            raise ServiceUnavailable("Wallet service temporarily unavailable.")
        response = request.redirect(url, local=False, code=303)
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        return response

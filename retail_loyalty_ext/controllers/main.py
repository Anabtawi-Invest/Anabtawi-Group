# -*- coding: utf-8 -*-
import json
from odoo import http
from odoo.http import request
from odoo.addons.portal.controllers.portal import CustomerPortal


class RetailLoyaltyWebController(http.Controller):

    @http.route(["/loyalty/join", "/loyalty/join/<int:branch_id>"], type="http", auth="public", website=True, sitemap=False)
    def loyalty_join(self, branch_id=None, **kw):
        branch = request.env["pos.config"].sudo().browse(branch_id).exists() if branch_id else None
        return request.render(
            "retail_loyalty_ext.loyalty_join_page",
            {"branch": branch, "error": kw.get("error")},
        )

    @http.route("/loyalty/join/submit", type="http", auth="public", website=True, methods=["POST"], csrf=True)
    def loyalty_join_submit(self, **post):
        mobile = (post.get("mobile") or "").strip()
        if not mobile:
            return request.redirect("/loyalty/join?error=Please+enter+your+mobile+number")
        partner = request.env["res.partner"].sudo().find_or_create_loyalty_member(
            mobile=mobile,
            name=(post.get("name") or "").strip(),
            birthday=post.get("birthday") or False,
            discovery_source=post.get("discovery_source") or "in_store",
            branch_id=int(post.get("branch_id")) if post.get("branch_id") else False,
        )
        return request.redirect(f"/loyalty/card/{partner.loyalty_qr_token}")

    @http.route("/loyalty/card/<string:token>", type="http", auth="public", website=True, sitemap=False)
    def loyalty_digital_card(self, token, **kw):
        partner = request.env["res.partner"].sudo().search(
            [("loyalty_qr_token", "=", token), ("is_loyalty_member", "=", True)], limit=1
        )
        if not partner:
            return request.not_found()

        # Read standard Odoo loyalty.reward records from active loyalty programs
        rewards = request.env["loyalty.reward"].sudo().search(
            [("program_id.program_type", "=", "loyalty"), ("program_id.active", "=", True)],
            order="required_points asc",
        )
        icp = request.env["ir.config_parameter"].sudo()
        c_primary = icp.get_param("retail_loyalty.card_primary_color", "#2b1033")
        c_secondary = icp.get_param("retail_loyalty.card_secondary_color", "#6a2875")
        c_accent = icp.get_param("retail_loyalty.card_accent_color", "#b07d3c")
        if icp.get_param("retail_loyalty.card_use_tier_color", "False") == "True" and partner.loyalty_tier_id and partner.loyalty_tier_id.color_hex:
            c_accent = partner.loyalty_tier_id.color_hex

        card_style = {
            "brand_title": icp.get_param("retail_loyalty.card_brand_title", "Retail Loyalty"),
            "tagline": icp.get_param("retail_loyalty.card_tagline", "One Card · Every Branch · Earn Sweet Rewards"),
            "gradient": f"linear-gradient(135deg, {c_primary} 0%, {c_secondary} 60%, {c_accent} 100%)",
            "show_logo": icp.get_param("retail_loyalty.card_show_logo", "True") == "True",
            "company_id": request.env.company.id,
        }
        qr_code_val = partner.loyalty_primary_code or partner.loyalty_qr_token
        return request.render(
            "retail_loyalty_ext.loyalty_digital_card_page",
            {
                "partner": partner,
                "rewards": rewards,
                "card_style": card_style,
                "qr_url": f"/report/barcode/QR/{qr_code_val}?width=240&height=240",
            },
        )

    # Wallet Routes
    def _get_or_create_pass(self, partner, platform):
        Pass = request.env["retail.wallet.pass"].sudo()
        rec = Pass.search([("partner_id", "=", partner.id), ("platform", "=", platform)], limit=1)
        if not rec:
            rec = Pass.create(
                {"partner_id": partner.id, "platform": platform, "serial_number": f"LYL-{partner.id}-{platform}"}
            )
        return rec

    @http.route("/loyalty/wallet/apple/<string:token>.pkpass", type="http", auth="public", csrf=False)
    def download_apple_pass(self, token, **kw):
        partner = request.env["res.partner"].sudo().search(
            [("loyalty_qr_token", "=", token), ("is_loyalty_member", "=", True)], limit=1
        )
        if not partner:
            return request.not_found()
        wallet_pass = self._get_or_create_pass(partner, "apple")
        payload = wallet_pass.build_apple_pass_payload()
        cert_path = request.env["ir.config_parameter"].sudo().get_param("retail_wallet.apple_cert_path")
        if not cert_path:
            return request.make_response(
                json.dumps({"status": "apple_wallet_setup_required", "pass_preview": payload}, indent=2),
                headers=[("Content-Type", "application/json")],
            )
        return request.make_response(
            json.dumps(payload, indent=2),
            headers=[
                ("Content-Type", "application/vnd.apple.pkpass"),
                ("Content-Disposition", f'attachment; filename="loyalty_{partner.id}.pkpass"'),
            ],
        )

    @http.route("/loyalty/wallet/google/<string:token>", type="http", auth="public", csrf=False)
    def google_wallet_save(self, token, **kw):
        partner = request.env["res.partner"].sudo().search(
            [("loyalty_qr_token", "=", token), ("is_loyalty_member", "=", True)], limit=1
        )
        if not partner:
            return request.not_found()
        wallet_pass = self._get_or_create_pass(partner, "google")
        obj_payload = wallet_pass.build_google_wallet_object()
        sa_path = request.env["ir.config_parameter"].sudo().get_param("retail_wallet.google_sa_json_path")
        if not sa_path:
            return request.make_response(
                json.dumps({"status": "google_wallet_setup_required", "object_preview": obj_payload}, indent=2),
                headers=[("Content-Type", "application/json")],
            )
        return request.make_response(json.dumps(obj_payload, indent=2), headers=[("Content-Type", "application/json")])

    # Feedback Routes
    @http.route("/loyalty/feedback/<string:token>", type="http", auth="public", website=True, sitemap=False)
    def feedback_form(self, token, **kw):
        partner = request.env["res.partner"].sudo().search(
            [("loyalty_qr_token", "=", token), ("is_loyalty_member", "=", True)], limit=1
        )
        if not partner:
            return request.not_found()
        branches = request.env["pos.config"].sudo().search([], order="name")
        return request.render(
            "retail_loyalty_ext.loyalty_feedback_page",
            {"partner": partner, "branches": branches, "submitted": kw.get("submitted") == "1"},
        )

    @http.route("/loyalty/feedback/submit", type="http", auth="public", website=True, methods=["POST"], csrf=True)
    def feedback_submit(self, **post):
        token = post.get("token")
        partner = request.env["res.partner"].sudo().search(
            [("loyalty_qr_token", "=", token), ("is_loyalty_member", "=", True)], limit=1
        )
        if not partner:
            return request.not_found()
        request.env["retail.loyalty.feedback"].sudo().create(
            {
                "partner_id": partner.id,
                "branch_id": int(post.get("branch_id")) if post.get("branch_id") else False,
                "rating": max(1, min(5, int(post.get("rating") or 5))),
                "comment": post.get("comment") or "",
            }
        )
        return request.redirect(f"/loyalty/feedback/{token}?submitted=1")


class RetailLoyaltyPortal(CustomerPortal):

    def _prepare_home_portal_values(self, counters):
        values = super()._prepare_home_portal_values(counters)
        partner = request.env.user.partner_id
        if "loyalty_points" in counters:
            values["loyalty_points"] = int(partner.loyalty_points_balance or 0)
        return values

    @http.route("/my/loyalty", type="http", auth="user", website=True)
    def portal_my_loyalty(self, **kw):
        partner = request.env.user.partner_id
        if not partner.is_loyalty_member:
            partner.sudo().action_enroll_loyalty()
        return request.redirect(f"/loyalty/card/{partner.loyalty_qr_token}")

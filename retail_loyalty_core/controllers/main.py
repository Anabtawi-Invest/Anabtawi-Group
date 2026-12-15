# -*- coding: utf-8 -*-
from odoo import http, _
from odoo.http import request
from odoo.addons.portal.controllers.portal import CustomerPortal


class RetailLoyaltyWebController(http.Controller):

    @http.route(
        ["/loyalty/join", "/loyalty/join/<int:branch_id>"],
        type="http",
        auth="public",
        website=True,
        sitemap=False,
    )
    def loyalty_join(self, branch_id=None, **kw):
        branch = None
        if branch_id:
            branch = request.env["pos.config"].sudo().browse(branch_id).exists()
        branches = request.env["pos.config"].sudo().search([], order="name")
        return request.render(
            "retail_loyalty_core.loyalty_join_page",
            {
                "branch": branch,
                "branches": branches,
                "error": kw.get("error"),
            },
        )

    @http.route(
        "/loyalty/join/submit",
        type="http",
        auth="public",
        website=True,
        methods=["POST"],
        csrf=True,
    )
    def loyalty_join_submit(self, **post):
        mobile = (post.get("mobile") or "").strip()
        name = (post.get("name") or "").strip()
        birthday = post.get("birthday") or False
        discovery = post.get("discovery_source") or "in_store"
        branch_id = int(post.get("branch_id")) if post.get("branch_id") else False

        if not mobile:
            return request.redirect("/loyalty/join?error=Please+enter+your+mobile+number")

        partner = request.env["res.partner"].sudo().find_or_create_loyalty_member(
            mobile=mobile,
            name=name,
            birthday=birthday,
            discovery_source=discovery,
            branch_id=branch_id,
        )
        return request.redirect(f"/loyalty/card/{partner.loyalty_qr_token}")

    @http.route(
        "/loyalty/card/<string:token>",
        type="http",
        auth="public",
        website=True,
        sitemap=False,
    )
    def loyalty_digital_card(self, token, **kw):
        partner = (
            request.env["res.partner"]
            .sudo()
            .search([("loyalty_qr_token", "=", token), ("is_loyalty_member", "=", True)], limit=1)
        )
        if not partner:
            return request.not_found()

        rewards = (
            request.env["retail.loyalty.reward.catalog"]
            .sudo()
            .search([("active", "=", True), ("is_paused", "=", False)], order="points_cost")
        )
        ledger = (
            request.env["retail.loyalty.ledger"]
            .sudo()
            .search([("partner_id", "=", partner.id)], limit=15, order="create_date desc")
        )
        stamps = (
            request.env["retail.loyalty.stamp.card"]
            .sudo()
            .search([("partner_id", "=", partner.id)])
        )
        icp = request.env["ir.config_parameter"].sudo()
        c_primary = icp.get_param("retail_loyalty.card_primary_color", "#2b1033")
        c_secondary = icp.get_param("retail_loyalty.card_secondary_color", "#6a2875")
        c_accent = icp.get_param("retail_loyalty.card_accent_color", "#b07d3c")
        use_tier_color = icp.get_param("retail_loyalty.card_use_tier_color", "False") == "True"
        if use_tier_color and hasattr(partner, "loyalty_tier_id") and partner.loyalty_tier_id and partner.loyalty_tier_id.color_hex:
            c_accent = partner.loyalty_tier_id.color_hex

        card_style = {
            "brand_title": icp.get_param("retail_loyalty.card_brand_title", "Retail Loyalty"),
            "tagline": icp.get_param("retail_loyalty.card_tagline", "One Card · Every Branch · Earn Sweet Rewards"),
            "gradient": f"linear-gradient(135deg, {c_primary} 0%, {c_secondary} 60%, {c_accent} 100%)",
            "show_logo": icp.get_param("retail_loyalty.card_show_logo", "True") == "True",
            "company_id": request.env.company.id,
        }
        return request.render(
            "retail_loyalty_core.loyalty_digital_card_page",
            {
                "partner": partner,
                "rewards": rewards,
                "ledger": ledger,
                "stamps": stamps,
                "card_style": card_style,
                "qr_url": f"/report/barcode/QR/{partner.loyalty_member_code}?width=240&height=240",
            },
        )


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

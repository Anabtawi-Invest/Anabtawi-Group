# -*- coding: utf-8 -*-
import json
from odoo import http
from odoo.http import request


class RetailFeedbackController(http.Controller):

    @http.route("/loyalty/feedback/<string:token>", type="http", auth="public", website=True, sitemap=False)
    def feedback_form(self, token, **kw):
        partner = (
            request.env["res.partner"]
            .sudo()
            .search([("loyalty_qr_token", "=", token), ("is_loyalty_member", "=", True)], limit=1)
        )
        if not partner:
            return request.not_found()
        branches = request.env["pos.config"].sudo().search([], order="name")
        return request.render(
            "retail_loyalty_feedback.loyalty_feedback_page",
            {
                "partner": partner,
                "branches": branches,
                "submitted": kw.get("submitted") == "1",
            },
        )

    @http.route("/loyalty/feedback/submit", type="http", auth="public", website=True, methods=["POST"], csrf=True)
    def feedback_submit(self, **post):
        token = post.get("token")
        partner = (
            request.env["res.partner"]
            .sudo()
            .search([("loyalty_qr_token", "=", token), ("is_loyalty_member", "=", True)], limit=1)
        )
        if not partner:
            return request.not_found()

        rating = max(1, min(5, int(post.get("rating") or 5)))
        branch_id = int(post.get("branch_id")) if post.get("branch_id") else False
        request.env["retail.loyalty.feedback"].sudo().create(
            {
                "partner_id": partner.id,
                "branch_id": branch_id,
                "rating": rating,
                "comment": post.get("comment") or "",
            }
        )
        return request.redirect(f"/loyalty/feedback/{token}?submitted=1")

    @http.route("/api/v1/loyalty/feedback", type="http", auth="public", methods=["POST"], csrf=False)
    def api_submit_feedback(self, **kw):
        payload = json.loads(request.httprequest.data or "{}")
        token = payload.get("token")
        partner = (
            request.env["res.partner"]
            .sudo()
            .search([("loyalty_qr_token", "=", token), ("is_loyalty_member", "=", True)], limit=1)
        )
        if not partner:
            return request.make_response(
                json.dumps({"ok": False, "error": "Member not found"}),
                headers=[("Content-Type", "application/json")],
                status=404,
            )
        fb = request.env["retail.loyalty.feedback"].sudo().create(
            {
                "partner_id": partner.id,
                "branch_id": payload.get("branch_id") or False,
                "rating": max(1, min(5, int(payload.get("rating") or 5))),
                "comment": payload.get("comment") or "",
            }
        )
        return request.make_response(
            json.dumps({"ok": True, "feedback_id": fb.id}),
            headers=[("Content-Type", "application/json")],
        )

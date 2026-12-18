# -*- coding: utf-8 -*-
import json
from odoo import http
from odoo.http import request
from ..models.res_partner import normalize_jo_mobile


def _json_response(data, status=200):
    return request.make_response(
        json.dumps(data, default=str),
        headers=[("Content-Type", "application/json")],
        status=status,
    )


class RetailLoyaltyMobileAPI(http.Controller):
    """JSON endpoints powering Stage-2 Mobile App (Store + Loyalty) backed by standard Odoo loyalty.card."""

    @http.route("/api/v1/loyalty/register", type="http", auth="public", methods=["POST"], csrf=False)
    def api_register(self, **kw):
        try:
            payload = json.loads(request.httprequest.data or "{}")
            mobile = payload.get("mobile")
            if not mobile:
                return _json_response({"ok": False, "error": "mobile is required"}, status=400)
            partner = request.env["res.partner"].sudo().find_or_create_loyalty_member(
                mobile=mobile,
                name=payload.get("name"),
                birthday=payload.get("birthday"),
                discovery_source=payload.get("discovery_source") or "website",
                branch_id=payload.get("branch_id") or False,
            )
            return _json_response({"ok": True, "member": self._serialize_member(partner)})
        except Exception as exc:
            return _json_response({"ok": False, "error": str(exc)}, status=400)

    @http.route("/api/v1/loyalty/member", type="http", auth="public", methods=["GET"], csrf=False)
    def api_get_member(self, mobile=None, token=None, code=None, **kw):
        domain = [("is_loyalty_member", "=", True)]
        if token:
            domain.append(("loyalty_qr_token", "=", token))
        elif code:
            domain.append(("loyalty_primary_code", "=", code))
        elif mobile:
            domain.append(("loyalty_mobile_normalized", "=", normalize_jo_mobile(mobile)))
        else:
            return _json_response({"ok": False, "error": "Provide mobile, token, or code"}, status=400)

        partner = request.env["res.partner"].sudo().search(domain, limit=1)
        if not partner:
            return _json_response({"ok": False, "error": "Member not found"}, status=404)
        return _json_response({"ok": True, "member": self._serialize_member(partner)})

    @http.route("/api/v1/loyalty/rewards", type="http", auth="public", methods=["GET"], csrf=False)
    def api_get_rewards(self, **kw):
        rewards = request.env["loyalty.reward"].sudo().search(
            [("program_id.program_type", "=", "loyalty"), ("program_id.active", "=", True)],
            order="required_points asc",
        )
        data = [
            {
                "id": r.id,
                "program": r.program_id.name,
                "description": r.description,
                "required_points": r.required_points,
                "reward_type": r.reward_type,
                "discount": r.discount,
            }
            for r in rewards
        ]
        return _json_response({"ok": True, "rewards": data})

    @http.route("/api/v1/loyalty/feedback", type="http", auth="public", methods=["POST"], csrf=False)
    def api_submit_feedback(self, **kw):
        payload = json.loads(request.httprequest.data or "{}")
        token = payload.get("token")
        partner = request.env["res.partner"].sudo().search(
            [("loyalty_qr_token", "=", token), ("is_loyalty_member", "=", True)], limit=1
        )
        if not partner:
            return _json_response({"ok": False, "error": "Member not found"}, status=404)
        fb = request.env["retail.loyalty.feedback"].sudo().create(
            {
                "partner_id": partner.id,
                "branch_id": payload.get("branch_id") or False,
                "rating": max(1, min(5, int(payload.get("rating") or 5))),
                "comment": payload.get("comment") or "",
            }
        )
        return _json_response({"ok": True, "feedback_id": fb.id})

    def _serialize_member(self, partner):
        return {
            "id": partner.id,
            "name": partner.name,
            "phone": partner.loyalty_mobile_normalized,
            "card_code": partner.loyalty_primary_code,
            "qr_token": partner.loyalty_qr_token,
            "points_balance": partner.loyalty_points_balance,
            "lifetime_points": partner.loyalty_lifetime_points,
            "tier": partner.loyalty_tier_id.name if partner.loyalty_tier_id else "Bronze",
            "last_visit": partner.loyalty_last_visit_date,
            "card_url": partner.get_loyalty_card_url(),
        }

# -*- coding: utf-8 -*-
import json
from odoo import http, _
from odoo.http import request
from odoo.exceptions import UserError, ValidationError


def _json_response(data, status=200):
    return request.make_response(
        json.dumps(data, default=str),
        headers=[("Content-Type", "application/json")],
        status=status,
    )


class RetailLoyaltyMobileAPI(http.Controller):
    """JSON endpoints powering Stage 2 Retail Mobile App (Store + Loyalty) and POS lookups."""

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
            return _json_response(
                {
                    "ok": True,
                    "member": self._serialize_member(partner),
                }
            )
        except Exception as exc:
            return _json_response({"ok": False, "error": str(exc)}, status=400)

    @http.route("/api/v1/loyalty/member", type="http", auth="public", methods=["GET"], csrf=False)
    def api_get_member(self, mobile=None, token=None, code=None, **kw):
        domain = [("is_loyalty_member", "=", True)]
        if token:
            domain.append(("loyalty_qr_token", "=", token))
        elif code:
            domain.append(("loyalty_member_code", "=", code))
        elif mobile:
            from ..models.res_partner import normalize_jo_mobile
            domain.append(("loyalty_mobile_normalized", "=", normalize_jo_mobile(mobile)))
        else:
            return _json_response({"ok": False, "error": "Provide mobile, token, or code"}, status=400)

        partner = request.env["res.partner"].sudo().search(domain, limit=1)
        if not partner:
            return _json_response({"ok": False, "error": "Member not found"}, status=404)
        return _json_response({"ok": True, "member": self._serialize_member(partner)})

    @http.route("/api/v1/loyalty/rewards", type="http", auth="public", methods=["GET"], csrf=False)
    def api_get_rewards(self, **kw):
        rewards = (
            request.env["retail.loyalty.reward.catalog"]
            .sudo()
            .search([("active", "=", True), ("is_paused", "=", False)], order="points_cost")
        )
        data = [
            {
                "id": r.id,
                "name": r.name,
                "points_cost": r.points_cost,
                "reward_type": r.reward_type,
                "discount_amount": r.discount_amount,
                "description": r.description or "",
                "available_now": r.is_currently_available(),
            }
            for r in rewards
        ]
        return _json_response({"ok": True, "rewards": data})

    @http.route("/api/v1/loyalty/redeem", type="http", auth="public", methods=["POST"], csrf=False)
    def api_redeem_reward(self, **kw):
        try:
            payload = json.loads(request.httprequest.data or "{}")
            token = payload.get("token")
            reward_id = payload.get("reward_id")
            if not token or not reward_id:
                return _json_response({"ok": False, "error": "token and reward_id required"}, status=400)

            partner = (
                request.env["res.partner"]
                .sudo()
                .search([("loyalty_qr_token", "=", token), ("is_loyalty_member", "=", True)], limit=1)
            )
            reward = request.env["retail.loyalty.reward.catalog"].sudo().browse(int(reward_id)).exists()
            if not partner or not reward:
                return _json_response({"ok": False, "error": "Member or reward not found"}, status=404)
            if not reward.is_currently_available():
                return _json_response({"ok": False, "error": "Reward is currently unavailable"}, status=400)

            ledger = partner.redeem_loyalty_points(
                points=reward.points_cost,
                reward_id=reward.id,
                description=_("Redeemed %s", reward.name),
                branch_id=payload.get("branch_id") or False,
            )
            return _json_response(
                {
                    "ok": True,
                    "ledger_ref": ledger.name,
                    "new_balance": partner.loyalty_points_balance,
                }
            )
        except (UserError, ValidationError) as exc:
            return _json_response({"ok": False, "error": str(exc)}, status=400)

    @http.route("/api/v1/loyalty/history", type="http", auth="public", methods=["GET"], csrf=False)
    def api_history(self, token=None, limit=25, **kw):
        if not token:
            return _json_response({"ok": False, "error": "token required"}, status=400)
        partner = (
            request.env["res.partner"]
            .sudo()
            .search([("loyalty_qr_token", "=", token), ("is_loyalty_member", "=", True)], limit=1)
        )
        if not partner:
            return _json_response({"ok": False, "error": "Member not found"}, status=404)

        lines = (
            request.env["retail.loyalty.ledger"]
            .sudo()
            .search([("partner_id", "=", partner.id)], limit=int(limit), order="create_date desc")
        )
        history = [
            {
                "ref": l.name,
                "date": l.create_date,
                "type": l.transaction_type,
                "points": l.points,
                "amount_spent": l.amount_spent,
                "branch": l.branch_id.name if l.branch_id else l.channel,
                "description": l.description or "",
            }
            for l in lines
        ]
        return _json_response({"ok": True, "history": history})

    def _serialize_member(self, partner):
        data = {
            "id": partner.id,
            "name": partner.name,
            "mobile": partner.loyalty_mobile_normalized,
            "member_code": partner.loyalty_member_code,
            "qr_token": partner.loyalty_qr_token,
            "points_balance": partner.loyalty_points_balance,
            "lifetime_points": partner.loyalty_lifetime_points,
            "points_redeemed": partner.loyalty_points_redeemed,
            "visit_count": partner.loyalty_visit_count,
            "last_visit": partner.loyalty_last_visit_date,
            "card_url": partner.get_loyalty_card_url(),
        }
        if hasattr(partner, "loyalty_tier_id") and partner.loyalty_tier_id:
            data["tier"] = partner.loyalty_tier_id.name
        return data

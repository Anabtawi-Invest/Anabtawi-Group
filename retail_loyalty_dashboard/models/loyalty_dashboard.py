# -*- coding: utf-8 -*-
from datetime import datetime, timedelta
from odoo import api, fields, models


class RetailLoyaltyDashboard(models.AbstractModel):
    _name = "retail.loyalty.dashboard"
    _description = "Retail Loyalty Management Dashboard"

    @api.model
    def get_dashboard_data(self, date_from=None, date_to=None, branch_ids=None):
        Partner = self.env["res.partner"].sudo()
        Ledger = self.env["retail.loyalty.ledger"].sudo()
        PosOrder = self.env["pos.order"].sudo()
        PosConfig = self.env["pos.config"].sudo()
        Tier = self.env["retail.loyalty.tier"].sudo()
        Campaign = self.env["retail.loyalty.campaign"].sudo()
        Feedback = self.env["retail.loyalty.feedback"].sudo()
        icp = self.env["ir.config_parameter"].sudo()

        point_jod_value = float(icp.get_param("retail_loyalty.point_jod_value", "0.01"))
        inactivity_days = int(icp.get_param("retail_loyalty.inactivity_days", "30"))

        today = fields.Date.today()
        d_from = fields.Date.from_string(date_from) if date_from else (today - timedelta(days=30))
        d_to = fields.Date.from_string(date_to) if date_to else today
        dt_from = datetime.combine(d_from, datetime.min.time())
        dt_to = datetime.combine(d_to, datetime.max.time())
        cutoff_inactive = fields.Datetime.now() - timedelta(days=inactivity_days)

        branch_ids = [int(b) for b in (branch_ids or [])]

        # 1. Member KPIs
        total_members = Partner.search_count([("is_loyalty_member", "=", True)])
        new_members = Partner.search_count(
            [
                ("is_loyalty_member", "=", True),
                ("loyalty_join_date", ">=", dt_from),
                ("loyalty_join_date", "<=", dt_to),
            ]
        )
        inactive_members = Partner.search_count(
            [
                ("is_loyalty_member", "=", True),
                "|",
                ("loyalty_last_visit_date", "=", False),
                ("loyalty_last_visit_date", "<=", cutoff_inactive),
            ]
        )
        active_members = max(0, total_members - inactive_members)

        # Outstanding Points Liability (all-time balance across members)
        all_members = Partner.search([("is_loyalty_member", "=", True)])
        outstanding_points = round(sum(all_members.mapped("loyalty_points_balance")), 2)
        outstanding_jod_value = round(outstanding_points * point_jod_value, 2)

        # 2. Ledger Metrics in Period
        ledger_domain = [("create_date", ">=", dt_from), ("create_date", "<=", dt_to)]
        if branch_ids:
            ledger_domain.append(("branch_id", "in", branch_ids))
        ledger_lines = Ledger.search(ledger_domain)

        points_issued = round(
            sum(l.points for l in ledger_lines if l.points > 0), 2
        )
        points_redeemed = round(
            sum(abs(l.points) for l in ledger_lines if l.transaction_type == "redeem"), 2
        )
        redemption_rate = (
            round((points_redeemed / points_issued) * 100.0, 1) if points_issued > 0 else 0.0
        )

        # 3. Member vs. Non-Member POS ROI in Period
        pos_domain = [
            ("date_order", ">=", dt_from),
            ("date_order", "<=", dt_to),
            ("state", "in", ("paid", "done", "invoiced")),
            ("amount_total", ">", 0),
        ]
        if branch_ids:
            pos_domain.append(("config_id", "in", branch_ids))
        pos_orders = PosOrder.search(pos_domain)

        member_orders = pos_orders.filtered(lambda o: o.partner_id and o.partner_id.is_loyalty_member)
        non_member_orders = pos_orders - member_orders

        member_rev = sum(member_orders.mapped("amount_total"))
        non_member_rev = sum(non_member_orders.mapped("amount_total"))
        total_rev = member_rev + non_member_rev

        member_aov = round(member_rev / len(member_orders), 2) if member_orders else 0.0
        non_member_aov = round(non_member_rev / len(non_member_orders), 2) if non_member_orders else 0.0
        loyalty_revenue_share = round((member_rev / total_rev) * 100.0, 1) if total_rev > 0 else 0.0

        # 4. Branch-by-Branch + Online Channel Breakdown
        configs = PosConfig.search([] if not branch_ids else [("id", "in", branch_ids)], order="name")
        branches_data = []
        for cfg in configs:
            b_orders = pos_orders.filtered(lambda o: o.config_id.id == cfg.id)
            b_mem_orders = b_orders.filtered(lambda o: o.partner_id and o.partner_id.is_loyalty_member)
            b_ledger = ledger_lines.filtered(lambda l: l.branch_id.id == cfg.id)
            b_fb = Feedback.search(
                [("branch_id", "=", cfg.id), ("create_date", ">=", dt_from), ("create_date", "<=", dt_to)]
            )
            avg_rating = round(sum(b_fb.mapped("rating")) / len(b_fb), 2) if b_fb else 0.0
            b_joins = Partner.search_count(
                [
                    ("is_loyalty_member", "=", True),
                    ("loyalty_join_branch_id", "=", cfg.id),
                    ("loyalty_join_date", ">=", dt_from),
                    ("loyalty_join_date", "<=", dt_to),
                ]
            )
            branches_data.append(
                {
                    "id": cfg.id,
                    "name": cfg.name,
                    "new_members": b_joins,
                    "loyalty_orders": len(b_mem_orders),
                    "loyalty_sales": round(sum(b_mem_orders.mapped("amount_total")), 2),
                    "total_sales": round(sum(b_orders.mapped("amount_total")), 2),
                    "points_issued": round(sum(l.points for l in b_ledger if l.points > 0), 2),
                    "points_redeemed": round(
                        sum(abs(l.points) for l in b_ledger if l.transaction_type == "redeem"), 2
                    ),
                    "avg_rating": avg_rating,
                }
            )

        # Online / Stage 2 Mobile App Channel row
        online_ledger = ledger_lines.filtered(lambda l: l.channel == "online")
        if online_ledger or not branch_ids:
            branches_data.append(
                {
                    "id": 0,
                    "name": "Mobile App / Online Store (Stage 2)",
                    "new_members": 0,
                    "loyalty_orders": len(online_ledger.filtered(lambda l: l.transaction_type == "earn")),
                    "loyalty_sales": round(sum(online_ledger.mapped("amount_spent")), 2),
                    "total_sales": round(sum(online_ledger.mapped("amount_spent")), 2),
                    "points_issued": round(sum(l.points for l in online_ledger if l.points > 0), 2),
                    "points_redeemed": round(
                        sum(abs(l.points) for l in online_ledger if l.transaction_type == "redeem"), 2
                    ),
                    "avg_rating": 0.0,
                }
            )

        # 5. Tiers Breakdown
        tiers_data = []
        for tier in Tier.search([("active", "=", True)], order="min_lifetime_points asc"):
            tiers_data.append(
                {
                    "id": tier.id,
                    "name": tier.name,
                    "color": tier.color_hex or "#6a2875",
                    "min_points": tier.min_lifetime_points,
                    "multiplier": tier.points_multiplier,
                    "member_count": tier.member_count,
                }
            )

        # 6. Top Rewards
        reward_counts = {}
        for l in ledger_lines.filtered(lambda x: x.transaction_type == "redeem" and x.reward_id):
            rname = l.reward_id.name
            reward_counts[rname] = reward_counts.get(rname, 0) + 1
        top_rewards = sorted(
            [{"name": k, "count": v} for k, v in reward_counts.items()],
            key=lambda x: x["count"],
            reverse=True,
        )[:5]

        # 7. Campaigns & Feedback Summary
        campaigns_data = [
            {
                "name": c.name,
                "type": c.campaign_type,
                "sent": c.sent_count,
                "converted": c.converted_count,
                "rate": c.conversion_rate,
            }
            for c in Campaign.search([("active", "=", True)])
        ]
        all_fb = Feedback.search([("create_date", ">=", dt_from), ("create_date", "<=", dt_to)])
        needs_attention = Feedback.search_count([("needs_attention", "=", True)])

        return {
            "date_from": str(d_from),
            "date_to": str(d_to),
            "all_branches": [{"id": c.id, "name": c.name} for c in PosConfig.search([], order="name")],
            "kpis": {
                "total_members": total_members,
                "new_members": new_members,
                "active_members": active_members,
                "inactive_members": inactive_members,
                "inactivity_days": inactivity_days,
                "points_issued": points_issued,
                "points_redeemed": points_redeemed,
                "outstanding_points": outstanding_points,
                "outstanding_jod_value": outstanding_jod_value,
                "redemption_rate": redemption_rate,
                "member_aov": member_aov,
                "non_member_aov": non_member_aov,
                "loyalty_revenue_share": loyalty_revenue_share,
                "avg_rating": round(sum(all_fb.mapped("rating")) / len(all_fb), 2) if all_fb else 0.0,
                "feedback_count": len(all_fb),
                "needs_attention": needs_attention,
            },
            "branches": branches_data,
            "tiers": tiers_data,
            "top_rewards": top_rewards,
            "campaigns": campaigns_data,
        }

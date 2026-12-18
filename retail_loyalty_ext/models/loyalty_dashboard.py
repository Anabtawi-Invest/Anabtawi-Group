# -*- coding: utf-8 -*-
from datetime import datetime, timedelta
from odoo import api, fields, models


class RetailLoyaltyDashboard(models.AbstractModel):
    _name = "retail.loyalty.dashboard"
    _description = "Retail Loyalty Executive Dashboard"

    @api.model
    def get_dashboard_data(self, date_from=None, date_to=None, branch_ids=None):
        Partner = self.env["res.partner"].sudo()
        LoyaltyCard = self.env["loyalty.card"].sudo()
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

        # 1. Members & Standard loyalty.card Liability
        total_members = Partner.search_count([("is_loyalty_member", "=", True)])
        new_members = Partner.search_count(
            [("is_loyalty_member", "=", True), ("loyalty_join_date", ">=", dt_from), ("loyalty_join_date", "<=", dt_to)]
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

        cards = LoyaltyCard.search([("program_id.program_type", "=", "loyalty"), ("program_id.active", "=", True)])
        outstanding_points = round(sum(cards.mapped("points")), 2)
        lifetime_points_total = round(sum(cards.mapped("lifetime_points")), 2)
        outstanding_jod_value = round(outstanding_points * point_jod_value, 2)

        # 2. POS Orders ROI (Member vs Non-Member)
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

        # 3. Branch-by-Branch Leaderboard
        configs = PosConfig.search([] if not branch_ids else [("id", "in", branch_ids)], order="name")
        branches_data = []
        for cfg in configs:
            b_orders = pos_orders.filtered(lambda o: o.config_id.id == cfg.id)
            b_mem_orders = b_orders.filtered(lambda o: o.partner_id and o.partner_id.is_loyalty_member)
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
                    "avg_rating": avg_rating,
                }
            )

        tiers_data = [
            {
                "id": t.id,
                "name": t.name,
                "color": t.color_hex or "#6a2875",
                "member_count": t.member_count,
            }
            for t in Tier.search([("active", "=", True)], order="min_lifetime_points asc")
        ]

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
                "outstanding_points": outstanding_points,
                "lifetime_points_total": lifetime_points_total,
                "outstanding_jod_value": outstanding_jod_value,
                "member_aov": member_aov,
                "non_member_aov": non_member_aov,
                "loyalty_revenue_share": loyalty_revenue_share,
                "avg_rating": round(sum(all_fb.mapped("rating")) / len(all_fb), 2) if all_fb else 0.0,
                "feedback_count": len(all_fb),
                "needs_attention": needs_attention,
            },
            "branches": branches_data,
            "tiers": tiers_data,
            "campaigns": campaigns_data,
        }

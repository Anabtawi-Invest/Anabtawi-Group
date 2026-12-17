# -*- coding: utf-8 -*-
from odoo import api, fields, models, _


class PosOrder(models.Model):
    _inherit = "pos.order"

    retail_loyalty_processed = fields.Boolean(
        string="Loyalty Processed",
        default=False,
        copy=False,
    )

    def _get_loyalty_eligible_amount(self):
        """Compute JOD amount eligible for points based on configuration."""
        self.ensure_one()
        basis = (
            self.env["ir.config_parameter"]
            .sudo()
            .get_param("retail_loyalty.calc_basis", "after_discount")
        )
        if basis == "before_discount":
            return sum(line.price_unit * line.qty for line in self.lines if line.price_unit > 0)
        return abs(self.amount_total)

    def _get_loyalty_tier_multiplier(self, partner):
        """Hook for retail_loyalty_tiers to apply Bronze/Silver/Gold/Platinum bonus."""
        return 1.0

    def _process_retail_loyalty(self):
        """Award or reverse Retail loyalty points & stamps when a POS order is paid/done."""
        icp = self.env["ir.config_parameter"].sudo()
        points_per_jod = float(icp.get_param("retail_loyalty.points_per_jod", "1.0"))
        reverse_on_refund = icp.get_param("retail_loyalty.reverse_on_refund", "True") == "True"
        Ledger = self.env["retail.loyalty.ledger"].sudo()
        QuietHour = self.env["retail.loyalty.quiet.hour"].sudo()
        StampProgram = self.env["retail.loyalty.stamp.program"].sudo()
        StampCard = self.env["retail.loyalty.stamp.card"].sudo()
        UnifiedProgram = self.env["retail.loyalty.program"].sudo()

        for order in self:
            if order.retail_loyalty_processed or not order.partner_id:
                continue
            if order.state not in ("paid", "done", "invoiced"):
                continue

            partner = order.partner_id
            if not partner.is_loyalty_member:
                continue

            # Guard against duplicate ledger entries
            existing = Ledger.search_count([("pos_order_id", "=", order.id)])
            if existing:
                order.retail_loyalty_processed = True
                continue

            branch_id = order.config_id.id if order.config_id else False

            # Handle Refund / Negative Order
            if order.amount_total < 0:
                if reverse_on_refund:
                    pts_to_reverse = round(abs(order.amount_total) * points_per_jod, 2)
                    if pts_to_reverse > 0:
                        Ledger.create(
                            {
                                "partner_id": partner.id,
                                "points": -pts_to_reverse,
                                "transaction_type": "refund",
                                "amount_spent": order.amount_total,
                                "branch_id": branch_id,
                                "pos_order_id": order.id,
                                "description": _("Points reversed for POS refund %s", order.name),
                            }
                        )
                        partner._on_loyalty_points_changed()
                order.retail_loyalty_processed = True
                continue

            # Normal Purchase Earn (checks unified Programs Hub first, falls back to Settings)
            eligible_amt = order._get_loyalty_eligible_amount()
            effective_rate = points_per_jod
            spend_progs = UnifiedProgram.search(
                [("active", "=", True), ("program_type", "=", "points_spend")]
            ).filtered(lambda p: not p.branch_ids or (branch_id and branch_id in p.branch_ids.ids))
            if spend_progs:
                sp = spend_progs[0]
                if order.amount_total < sp.min_order_amount:
                    effective_rate = 0.0
                else:
                    effective_rate = sp.points_per_jod
                    if sp.calc_basis == "before_discount":
                        eligible_amt = sum(
                            l.price_unit * l.qty for l in order.lines if l.price_unit > 0
                        )

            quiet_mult = QuietHour.get_active_multiplier(branch_id=branch_id, dt=order.date_order)
            unified_qh = UnifiedProgram.search(
                [("active", "=", True), ("program_type", "=", "quiet_hour")]
            )
            for qh in unified_qh:
                if qh.is_quiet_hour_active_now(branch_id=branch_id, dt=order.date_order):
                    quiet_mult = max(quiet_mult, qh.multiplier)

            tier_mult = order._get_loyalty_tier_multiplier(partner)
            total_mult = max(1.0, quiet_mult) * max(1.0, tier_mult)
            points_earned = round(eligible_amt * effective_rate * total_mult, 2)

            # Cashback Programs (if active)
            cashback_progs = UnifiedProgram.search(
                [("active", "=", True), ("program_type", "=", "cashback")]
            ).filtered(lambda p: not p.branch_ids or (branch_id and branch_id in p.branch_ids.ids))
            point_jod_val = float(icp.get_param("retail_loyalty.point_jod_value", "0.01")) or 0.01
            for cb in cashback_progs:
                if order.amount_total >= cb.min_order_amount and cb.cashback_percent > 0:
                    cb_jod = order.amount_total * (cb.cashback_percent / 100.0)
                    points_earned += round(cb_jod / point_jod_val, 2)

            if points_earned > 0:
                partner.award_loyalty_points(
                    points=points_earned,
                    transaction_type="bonus" if quiet_mult > 1.0 else "earn",
                    description=_("POS Purchase %s", order.name),
                    branch_id=branch_id,
                    pos_order_id=order.id,
                    amount_spent=order.amount_total,
                    is_quiet_hour=(quiet_mult > 1.0),
                )

            # Stamp Programs
            active_programs = StampProgram.search([("active", "=", True)])
            for prog in active_programs:
                stamps_to_add = 0
                if not prog.qualifying_product_ids:
                    stamps_to_add = 1
                else:
                    qual_ids = set(prog.qualifying_product_ids.ids)
                    stamps_to_add = int(
                        sum(l.qty for l in order.lines if l.product_id.id in qual_ids and l.qty > 0)
                    )
                if stamps_to_add > 0:
                    card = StampCard.search(
                        [("partner_id", "=", partner.id), ("program_id", "=", prog.id)],
                        limit=1,
                    )
                    if not card:
                        card = StampCard.create(
                            {"partner_id": partner.id, "program_id": prog.id}
                        )
                    card.add_stamps(stamps_to_add)

            order.retail_loyalty_processed = True

    @api.model_create_multi
    def create(self, vals_list):
        orders = super().create(vals_list)
        orders._process_retail_loyalty()
        return orders

    def write(self, vals):
        res = super().write(vals)
        if "state" in vals or "partner_id" in vals:
            self._process_retail_loyalty()
        return res

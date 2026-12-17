# -*- coding: utf-8 -*-
from datetime import datetime
import pytz
from odoo import api, fields, models


class RetailLoyaltyProgram(models.Model):
    _name = "retail.loyalty.program"
    _description = "Unified Loyalty Program Hub"
    _order = "sequence, id"

    name = fields.Char(string="Program Name", required=True, translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(string="Active", default=True)
    program_type = fields.Selection(
        [
            ("points_spend", "Points per Spend (e.g. 1 pt / 1 JOD)"),
            ("stamp", "Stamp Card (Buy N, Get 1 Free)"),
            ("cashback", "Cashback Rewards (% Back)"),
            ("quiet_hour", "Quiet-Hour / Happy-Hour Multiplier"),
            ("referral", "Refer-a-Friend Bonus"),
            ("welcome", "Welcome / Sign-Up Bonus"),
        ],
        string="Program Type",
        required=True,
        default="points_spend",
    )
    description = fields.Text(string="Marketing Description", translate=True)
    branch_ids = fields.Many2many(
        "pos.config",
        string="Participating Branches",
        help="Leave empty to apply across all branches.",
    )
    color = fields.Integer(string="Card Color", compute="_compute_color")

    # Spend & Cashback Rules
    points_per_jod = fields.Float(string="Points per 1 JOD", default=1.0)
    min_order_amount = fields.Float(string="Minimum Order (JOD)", default=0.0)
    calc_basis = fields.Selection(
        [
            ("after_discount", "After Discounts (Final Total)"),
            ("before_discount", "Before Discounts (Subtotal)"),
        ],
        string="Calculation Basis",
        default="after_discount",
    )
    cashback_percent = fields.Float(string="Cashback (%)", default=5.0)
    points_expiry_days = fields.Integer(
        string="Points Expiry (Days)",
        default=0,
        help="0 = Points never expire.",
    )

    # Stamp Rules
    stamps_required = fields.Integer(string="Stamps Required", default=5)
    qualifying_product_ids = fields.Many2many(
        "product.product",
        string="Qualifying Products",
        help="Leave empty to award 1 stamp per visit.",
    )
    reward_product_id = fields.Many2one(
        "product.product",
        string="Free Reward Product",
    )

    # Quiet-Hour Rules
    multiplier = fields.Float(string="Points Multiplier", default=2.0)
    mon = fields.Boolean("Mon")
    tue = fields.Boolean("Tue", default=True)
    wed = fields.Boolean("Wed", default=True)
    thu = fields.Boolean("Thu", default=True)
    fri = fields.Boolean("Fri")
    sat = fields.Boolean("Sat")
    sun = fields.Boolean("Sun")
    hour_from = fields.Float(string="From Hour (24h)", default=14.0)
    hour_to = fields.Float(string="To Hour (24h)", default=17.0)

    # Welcome / Referral Rules
    welcome_points = fields.Float(string="Welcome Bonus Points", default=50.0)
    referrer_points = fields.Float(string="Referrer Bonus Points", default=100.0)
    referee_points = fields.Float(string="Invited Friend Bonus Points", default=50.0)

    rule_summary = fields.Char(string="Rule Summary", compute="_compute_rule_summary")

    @api.depends("program_type")
    def _compute_color(self):
        palette = {
            "points_spend": 4,
            "stamp": 10,
            "cashback": 3,
            "quiet_hour": 2,
            "referral": 6,
            "welcome": 8,
        }
        for rec in self:
            rec.color = palette.get(rec.program_type, 0)

    @api.depends(
        "program_type",
        "points_per_jod",
        "stamps_required",
        "cashback_percent",
        "multiplier",
        "referrer_points",
        "welcome_points",
    )
    def _compute_rule_summary(self):
        for rec in self:
            if rec.program_type == "points_spend":
                rec.rule_summary = f"{rec.points_per_jod:g} pts per 1 JOD"
            elif rec.program_type == "stamp":
                rec.rule_summary = f"Collect {rec.stamps_required} stamps → 1 Free"
            elif rec.program_type == "cashback":
                rec.rule_summary = f"{rec.cashback_percent:g}% cashback in points"
            elif rec.program_type == "quiet_hour":
                rec.rule_summary = f"{rec.multiplier:g}× Bonus Points ({int(rec.hour_from)}:00–{int(rec.hour_to)}:00)"
            elif rec.program_type == "referral":
                rec.rule_summary = f"{rec.referrer_points:g} pts referrer / {rec.referee_points:g} pts friend"
            elif rec.program_type == "welcome":
                rec.rule_summary = f"+{rec.welcome_points:g} pts on registration"
            else:
                rec.rule_summary = ""

    def action_toggle_active(self):
        for rec in self:
            rec.active = not rec.active

    def is_quiet_hour_active_now(self, branch_id=False, dt=None):
        self.ensure_one()
        if not self.active or self.program_type != "quiet_hour":
            return False
        if self.branch_ids and branch_id and branch_id not in self.branch_ids.ids:
            return False
        tz = pytz.timezone(self.env.user.tz or "Asia/Amman")
        now = (dt or datetime.now()).astimezone(tz) if (dt and dt.tzinfo) else datetime.now(tz)
        day_fields = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
        if not getattr(self, day_fields[now.weekday()], False):
            return False
        current_hour = now.hour + now.minute / 60.0
        return self.hour_from <= current_hour <= self.hour_to

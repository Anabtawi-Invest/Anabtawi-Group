# -*- coding: utf-8 -*-
from datetime import datetime
import pytz
from odoo import api, fields, models


class RetailLoyaltyRewardCatalog(models.Model):
    _name = "retail.loyalty.reward.catalog"
    _description = "Retail Loyalty Reward Catalog"
    _order = "sequence, points_cost, id"

    name = fields.Char(string="Reward Name", required=True, translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    is_paused = fields.Boolean(
        string="Paused",
        default=False,
        help="Temporarily pause this reward without deleting it.",
    )
    points_cost = fields.Float(string="Points Required", required=True, digits=(16, 2))
    reward_type = fields.Selection(
        [
            ("discount", "Fixed JOD Discount"),
            ("free_product", "Free Product"),
            ("gift", "Special Gift / Voucher"),
        ],
        string="Reward Type",
        required=True,
        default="free_product",
    )
    discount_amount = fields.Float(string="Discount (JOD)", digits=(16, 3))
    product_id = fields.Many2one(
        "product.product",
        string="Reward Product",
        help="Optional product linked for POS/Online Store redemption.",
    )
    image_1920 = fields.Image(string="Reward Image", max_width=1024, max_height=1024)
    description = fields.Text(string="Description", translate=True)
    available_days = fields.Selection(
        [
            ("all", "Every Day"),
            ("weekdays", "Sunday - Thursday"),
            ("weekend", "Friday - Saturday"),
        ],
        string="Eligible Days",
        default="all",
    )
    hour_from = fields.Float(string="Available From (Hour)", default=0.0)
    hour_to = fields.Float(string="Available To (Hour)", default=24.0)

    def is_currently_available(self):
        self.ensure_one()
        if not self.active or self.is_paused:
            return False
        tz = pytz.timezone(self.env.user.tz or "Asia/Amman")
        now = datetime.now(tz)
        # Python weekday: Mon=0..Sun=6
        wd = now.weekday()
        if self.available_days == "weekdays" and wd in (4, 5):  # Fri, Sat
            return False
        if self.available_days == "weekend" and wd not in (4, 5):
            return False
        current_hour = now.hour + now.minute / 60.0
        if self.hour_to > self.hour_from:
            if not (self.hour_from <= current_hour <= self.hour_to):
                return False
        return True


class RetailLoyaltyQuietHour(models.Model):
    _name = "retail.loyalty.quiet.hour"
    _description = "Quiet-Hour Bonus Points Schedule"
    _order = "id"

    name = fields.Char(string="Promotion Name", required=True)
    active = fields.Boolean(default=True)
    multiplier = fields.Float(string="Points Multiplier", default=2.0, required=True)
    mon = fields.Boolean("Monday")
    tue = fields.Boolean("Tuesday", default=True)
    wed = fields.Boolean("Wednesday", default=True)
    thu = fields.Boolean("Thursday", default=True)
    fri = fields.Boolean("Friday")
    sat = fields.Boolean("Saturday")
    sun = fields.Boolean("Sunday")
    hour_from = fields.Float(string="From Hour (24h)", default=14.0, required=True)
    hour_to = fields.Float(string="To Hour (24h)", default=17.0, required=True)
    branch_ids = fields.Many2many(
        "pos.config",
        string="Applicable Branches",
        help="Leave empty to apply across all 22 branches.",
    )

    @api.model
    def get_active_multiplier(self, branch_id=False, dt=None):
        """Return the highest active quiet-hour multiplier for the given branch and time."""
        tz = pytz.timezone(self.env.user.tz or "Asia/Amman")
        now = (dt or datetime.now()).astimezone(tz) if (dt and dt.tzinfo) else datetime.now(tz)
        day_fields = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
        day_field = day_fields[now.weekday()]
        current_hour = now.hour + now.minute / 60.0

        rules = self.search([("active", "=", True), (day_field, "=", True)])
        best_mult = 1.0
        for rule in rules:
            if rule.branch_ids and branch_id and branch_id not in rule.branch_ids.ids:
                continue
            if rule.hour_from <= current_hour <= rule.hour_to:
                best_mult = max(best_mult, rule.multiplier)
        return best_mult

# -*- coding: utf-8 -*-
from datetime import timedelta
from odoo import api, fields, models, _


class RetailLoyaltyCampaign(models.Model):
    _name = "retail.loyalty.campaign"
    _description = "Loyalty Automated Campaign"
    _order = "id desc"

    name = fields.Char(string="Campaign Name", required=True)
    active = fields.Boolean(default=True)
    campaign_type = fields.Selection(
        [
            ("birthday", "Birthday Reward"),
            ("winback", "Inactivity Win-Back"),
            ("promo", "Promotional Offer"),
        ],
        string="Trigger Type",
        required=True,
        default="winback",
    )
    inactivity_days = fields.Integer(string="Inactivity Days", default=30)
    bonus_points = fields.Float(string="Bonus Points Awarded", default=50.0, digits=(16, 2))
    message_template = fields.Text(string="Message Text", required=True)
    log_ids = fields.One2many("retail.loyalty.campaign.log", "campaign_id", string="Send Logs")
    sent_count = fields.Integer(string="Sent", compute="_compute_stats")
    converted_count = fields.Integer(string="Returned & Purchased", compute="_compute_stats")
    conversion_rate = fields.Float(string="Conversion (%)", compute="_compute_stats")

    def _compute_stats(self):
        for camp in self:
            total = len(camp.log_ids)
            conv = len(camp.log_ids.filtered(lambda l: l.converted))
            camp.sent_count = total
            camp.converted_count = conv
            camp.conversion_rate = round((conv / total) * 100.0, 1) if total else 0.0

    def action_run_now(self):
        for camp in self:
            camp._execute_campaign()

    def _execute_campaign(self):
        self.ensure_one()
        Partner = self.env["res.partner"].sudo()
        Log = self.env["retail.loyalty.campaign.log"].sudo()
        today = fields.Date.today()

        if self.campaign_type == "birthday":
            members = Partner.search([("is_loyalty_member", "=", True), ("loyalty_birthday", "!=", False)])
            for m in members:
                if m.loyalty_birthday.month == today.month and m.loyalty_birthday.day == today.day:
                    already = Log.search_count(
                        [
                            ("campaign_id", "=", self.id),
                            ("partner_id", "=", m.id),
                            ("sent_date", ">=", fields.Datetime.to_datetime(f"{today.year}-01-01")),
                        ]
                    )
                    if not already:
                        self._send_to_member(m)

        elif self.campaign_type == "winback":
            cutoff = fields.Datetime.now() - timedelta(days=self.inactivity_days or 30)
            inactive_members = Partner.search(
                [
                    ("is_loyalty_member", "=", True),
                    ("loyalty_last_visit_date", "!=", False),
                    ("loyalty_last_visit_date", "<=", cutoff),
                ]
            )
            for m in inactive_members:
                already = Log.search_count(
                    [("campaign_id", "=", self.id), ("partner_id", "=", m.id), ("sent_date", ">=", cutoff)]
                )
                if not already:
                    self._send_to_member(m)

    def _send_to_member(self, partner):
        self.ensure_one()
        if self.bonus_points > 0:
            partner.award_bonus_points(self.bonus_points, description=_("Campaign: %s", self.name))
        self.env["retail.loyalty.campaign.log"].sudo().create(
            {
                "campaign_id": self.id,
                "partner_id": partner.id,
                "message_sent": self.message_template,
                "points_granted": self.bonus_points,
            }
        )
        if partner.email:
            partner.message_post(body=self.message_template, subject=self.name, message_type="comment")

    @api.model
    def _cron_run_automated_campaigns(self):
        for camp in self.search([("active", "=", True), ("campaign_type", "in", ("birthday", "winback"))]):
            camp._execute_campaign()
        for log in self.env["retail.loyalty.campaign.log"].sudo().search([("converted", "=", False)]):
            if log.partner_id.loyalty_last_visit_date and log.partner_id.loyalty_last_visit_date > log.sent_date:
                log.write({"converted": True, "converted_date": log.partner_id.loyalty_last_visit_date})


class RetailLoyaltyCampaignLog(models.Model):
    _name = "retail.loyalty.campaign.log"
    _description = "Loyalty Campaign Delivery & Conversion Log"
    _order = "sent_date desc, id desc"

    campaign_id = fields.Many2one("retail.loyalty.campaign", string="Campaign", required=True, ondelete="cascade")
    partner_id = fields.Many2one("res.partner", string="Member", required=True, ondelete="cascade")
    sent_date = fields.Datetime(string="Sent On", default=fields.Datetime.now)
    points_granted = fields.Float(string="Points Granted", digits=(16, 2))
    message_sent = fields.Text(string="Message")
    converted = fields.Boolean(string="Member Returned", default=False)
    converted_date = fields.Datetime(string="Return Date")

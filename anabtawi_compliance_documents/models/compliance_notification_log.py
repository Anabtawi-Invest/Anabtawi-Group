# -*- coding: utf-8 -*-
from odoo import fields, models

NOTIFICATION_KINDS = [
    ("reminder", "Reminder"),
    ("escalation", "Escalation"),
    ("expired", "Expiry Alert"),
]


class ComplianceNotificationLog(models.Model):
    _name = "compliance.notification.log"
    _description = "Compliance Notification Log"
    _order = "id desc"

    document_id = fields.Many2one(
        "compliance.document",
        string="Document",
        required=True,
        ondelete="cascade",
        index=True,
    )
    company_id = fields.Many2one(
        related="document_id.company_id", store=True, index=True
    )
    kind = fields.Selection(NOTIFICATION_KINDS, string="Type", required=True)
    date = fields.Date(
        string="Date", required=True, default=fields.Date.context_today, index=True
    )
    recipient_count = fields.Integer(string="Recipients")

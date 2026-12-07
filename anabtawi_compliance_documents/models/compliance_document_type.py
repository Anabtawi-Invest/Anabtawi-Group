# -*- coding: utf-8 -*-
from odoo import api, fields, models
from odoo.exceptions import ValidationError

ESCALATION_TARGETS = [
    ("none", "Nobody"),
    ("dept_manager", "Department Manager"),
    ("gm", "General Manager"),
    ("both", "Department Manager and General Manager"),
]

DOCUMENT_CATEGORIES = [
    ("license", "Factory, Facility and Professional Licences"),
    ("import_export", "Import and Export Licences and Certificates"),
    ("commercial", "Certificates of Origin and Commercial Documents"),
    ("vehicle", "Vehicle Licences and Insurance"),
    ("health_quality", "Health, Quality and Food Safety Certificates"),
    ("permit", "Government and Regulatory Permits"),
    ("insurance", "Insurance Policies"),
    ("contract", "Contracts and Agreements"),
    ("other", "Other"),
]


class ComplianceDocumentType(models.Model):
    _name = "compliance.document.type"
    _description = "Compliance Document Type"
    _order = "sequence, name"

    name = fields.Char(string="Document Type", required=True, translate=True)
    sequence = fields.Integer(string="Sequence", default=10)
    active = fields.Boolean(string="Active", default=True)
    category = fields.Selection(
        DOCUMENT_CATEGORIES, string="Category", required=True, default="other"
    )
    description = fields.Text(string="Description", translate=True)
    reminder_days = fields.Char(
        string="Reminder Days",
        required=True,
        default="90,60,30,15,7",
        help="Days before expiry when the responsible employee is reminded, "
        "separated by commas. Example: 90,60,30,15,7",
    )
    escalation1_days = fields.Integer(
        string="First Escalation (days before expiry)",
        default=30,
        help="If renewal has not started by this many days before expiry, escalate.",
    )
    escalation1_target = fields.Selection(
        ESCALATION_TARGETS,
        string="First Escalation To",
        required=True,
        default="dept_manager",
    )
    escalation2_days = fields.Integer(
        string="Second Escalation (days before expiry)",
        default=15,
    )
    escalation2_target = fields.Selection(
        ESCALATION_TARGETS,
        string="Second Escalation To",
        required=True,
        default="gm",
    )
    expired_target = fields.Selection(
        ESCALATION_TARGETS,
        string="After Expiry Notify",
        required=True,
        default="both",
        help="Receives a daily alert once the document has expired, until it is renewed. "
        "The responsible employee and the company Compliance Manager are always included.",
    )
    extra_user_ids = fields.Many2many(
        "res.users",
        string="Always Notify",
        domain=[("share", "=", False)],
        help="Users who receive every reminder and escalation for this document type.",
    )
    document_count = fields.Integer(
        string="Documents", compute="_compute_document_count"
    )

    def _compute_document_count(self):
        counts = dict(
            self.env["compliance.document"]._read_group(
                [("type_id", "in", self.ids)], ["type_id"], ["__count"]
            )
        )
        for doc_type in self:
            doc_type.document_count = counts.get(doc_type, 0)

    @api.constrains("reminder_days")
    def _check_reminder_days(self):
        for doc_type in self:
            doc_type._get_reminder_days()

    @api.constrains("escalation1_days", "escalation2_days")
    def _check_escalation_days(self):
        for doc_type in self:
            if doc_type.escalation1_days < 0 or doc_type.escalation2_days < 0:
                raise ValidationError(
                    self.env._("Escalation days cannot be negative.")
                )

    def _get_reminder_days(self):
        """Reminder thresholds as integers, largest first."""
        self.ensure_one()
        values = set()
        for part in (self.reminder_days or "").split(","):
            part = part.strip()
            if not part:
                continue
            if not part.isdigit():
                raise ValidationError(
                    self.env._(
                        "Reminder days must be whole numbers separated by commas, "
                        "for example 90,60,30,15,7."
                    )
                )
            values.add(int(part))
        return sorted(values, reverse=True)

    def action_view_documents(self):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "anabtawi_compliance_documents.action_compliance_document"
        )
        action["domain"] = [("type_id", "=", self.id)]
        action["context"] = {"default_type_id": self.id}
        return action

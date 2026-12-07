# -*- coding: utf-8 -*-
import logging

from markupsafe import Markup

from odoo import Command, api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools import clean_context

_logger = logging.getLogger(__name__)

STATES = [
    ("valid", "Valid"),
    ("expiring", "Expiring Soon"),
    ("expired", "Expired"),
    ("renewal", "Under Renewal"),
    ("renewed", "Renewed"),
    ("no_expiry", "No Expiry"),
]

GROUP_OWNER = "anabtawi_compliance_documents.group_compliance_owner"
GROUP_DEPT_MANAGER = "anabtawi_compliance_documents.group_compliance_dept_manager"

# Notification bookkeeping, reset whenever the expiry date changes.
NOTIFY_RESET_VALS = {
    "reminder_sent": False,
    "escalation1_sent_on": False,
    "escalation2_sent_on": False,
    "expired_alert_on": False,
}


class ComplianceDocument(models.Model):
    _name = "compliance.document"
    _description = "Compliance Document"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "expiry_date, id"

    name = fields.Char(string="Document Name", required=True, tracking=True)
    reference = fields.Char(string="Document Number", tracking=True)
    type_id = fields.Many2one(
        "compliance.document.type",
        string="Document Type",
        required=True,
        ondelete="restrict",
        tracking=True,
    )
    category = fields.Selection(related="type_id.category", store=True)
    active = fields.Boolean(string="Active", default=True)
    company_id = fields.Many2one(
        "res.company",
        string="Company",
        required=True,
        default=lambda self: self.env.company,
        tracking=True,
    )
    issuing_authority = fields.Char(string="Issuing Authority", tracking=True)
    partner_id = fields.Many2one("res.partner", string="Related Partner")
    vehicle_id = fields.Many2one("fleet.vehicle", string="Vehicle", tracking=True)
    issue_date = fields.Date(string="Issue Date", tracking=True)
    expiry_date = fields.Date(
        string="Expiry Date",
        tracking=True,
        help="Leave empty for documents that do not expire. They are kept in the "
        "register without reminders.",
    )
    days_to_expiry = fields.Integer(
        string="Days to Expiry", compute="_compute_days_to_expiry"
    )

    department_id = fields.Many2one(
        "hr.department",
        string="Responsible Department",
        required=True,
        tracking=True,
        domain="[('company_id', 'in', [company_id, False])]",
    )
    responsible_id = fields.Many2one(
        "hr.employee",
        string="Responsible Employee",
        required=True,
        tracking=True,
        domain="[('company_id', 'in', [company_id, False])]",
    )
    backup_id = fields.Many2one(
        "hr.employee",
        string="Backup Employee",
        tracking=True,
        domain="[('company_id', 'in', [company_id, False])]",
    )
    responsible_user_id = fields.Many2one(
        "res.users",
        string="Responsible User",
        related="responsible_id.user_id",
        store=True,
        index=True,
    )
    backup_user_id = fields.Many2one(
        "res.users",
        string="Backup User",
        related="backup_id.user_id",
        store=True,
        index=True,
    )
    department_manager_user_id = fields.Many2one(
        "res.users",
        string="Department Manager",
        compute="_compute_department_manager_user",
        store=True,
        index=True,
    )
    responsible_has_user = fields.Boolean(compute="_compute_responsible_has_user")

    state = fields.Selection(
        STATES,
        string="Status",
        required=True,
        default="valid",
        tracking=True,
        index=True,
        copy=False,
        group_expand="_group_expand_states",
    )
    renewal_started_on = fields.Date(string="Renewal Started On", copy=False)
    previous_id = fields.Many2one(
        "compliance.document", string="Previous Version", copy=False, index=True
    )
    renewal_ids = fields.One2many(
        "compliance.document", "previous_id", string="Renewed By"
    )
    notes = fields.Html(string="Notes")

    document_file = fields.Binary(string="Document Copy", attachment=True, copy=False)
    document_filename = fields.Char(string="File Name", copy=False)
    documents_document_id = fields.Many2one(
        "documents.document",
        string="File in Documents",
        readonly=True,
        copy=False,
    )

    reminder_sent = fields.Char(copy=False)
    escalation1_sent_on = fields.Date(copy=False)
    escalation2_sent_on = fields.Date(copy=False)
    expired_alert_on = fields.Date(copy=False)
    renewal_activity_id = fields.Many2one("mail.activity", copy=False)

    # ------------------------------------------------------------------
    # Computes and constraints
    # ------------------------------------------------------------------

    @api.depends("expiry_date")
    def _compute_days_to_expiry(self):
        today = fields.Date.context_today(self)
        for doc in self:
            doc.days_to_expiry = (doc.expiry_date - today).days if doc.expiry_date else 0

    @api.depends("department_id.manager_id.user_id")
    def _compute_department_manager_user(self):
        for doc in self:
            doc.department_manager_user_id = doc.department_id.manager_id.user_id

    @api.depends("responsible_id.user_id")
    def _compute_responsible_has_user(self):
        for doc in self:
            doc.responsible_has_user = bool(doc.responsible_id.user_id)

    @api.constrains("issue_date", "expiry_date")
    def _check_dates(self):
        for doc in self:
            if doc.issue_date and doc.expiry_date and doc.issue_date > doc.expiry_date:
                raise ValidationError(
                    self.env._("The issue date cannot be after the expiry date.")
                )

    def _group_expand_states(self, states, domain):
        return [key for key, _label in self._fields["state"].selection]

    # ------------------------------------------------------------------
    # CRUD
    # ------------------------------------------------------------------

    @api.model_create_multi
    def create(self, vals_list):
        docs = super().create(vals_list)
        docs = docs.with_context(clean_context(self.env.context))
        docs._refresh_state()
        docs.filtered("document_file")._sync_to_documents()
        docs._assign_compliance_groups()
        for doc in docs.filtered("previous_id"):
            doc._close_previous_version()
        return docs

    def write(self, vals):
        if "expiry_date" in vals:
            vals = dict(vals, **NOTIFY_RESET_VALS)
        res = super().write(vals)
        docs = self.with_context(clean_context(self.env.context))
        if "expiry_date" in vals or "type_id" in vals:
            docs._refresh_state(leave_renewal="expiry_date" in vals)
        if vals.get("document_file"):
            docs._sync_to_documents()
        if {"responsible_id", "backup_id", "department_id"} & set(vals):
            docs._assign_compliance_groups()
        return res

    # ------------------------------------------------------------------
    # Status
    # ------------------------------------------------------------------

    def _expiring_window(self):
        self.ensure_one()
        days = self.type_id._get_reminder_days()
        return days[0] if days else 30

    def _get_auto_state(self, today, leave_renewal=False):
        self.ensure_one()
        if self.state == "renewed":
            return "renewed"
        if self.state == "renewal" and not leave_renewal:
            return "renewal"
        if not self.expiry_date:
            return "no_expiry"
        left = (self.expiry_date - today).days
        if left < 0:
            return "expired"
        if left <= self._expiring_window():
            return "expiring"
        return "valid"

    def _refresh_state(self, leave_renewal=False):
        today = fields.Date.context_today(self)
        for doc in self:
            new_state = doc._get_auto_state(today, leave_renewal=leave_renewal)
            if new_state != doc.state:
                vals = {"state": new_state}
                if doc.state == "renewal":
                    vals["renewal_started_on"] = False
                super(ComplianceDocument, doc).write(vals)

    # ------------------------------------------------------------------
    # Buttons
    # ------------------------------------------------------------------

    def action_start_renewal(self):
        for doc in self:
            doc.write({
                "state": "renewal",
                "renewal_started_on": fields.Date.context_today(doc),
            })
            doc.message_post(body=self.env._("Renewal started."))

    def action_cancel_renewal(self):
        for doc in self.filtered(lambda d: d.state == "renewal"):
            doc._refresh_state(leave_renewal=True)
            doc.message_post(body=self.env._("Renewal cancelled."))

    def action_renew(self):
        """Open a new version prefilled from this document."""
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Renew Document"),
            "res_model": "compliance.document",
            "view_mode": "form",
            "target": "current",
            "context": {
                "default_previous_id": self.id,
                "default_name": self.name,
                "default_type_id": self.type_id.id,
                "default_company_id": self.company_id.id,
                "default_reference": self.reference,
                "default_issuing_authority": self.issuing_authority,
                "default_partner_id": self.partner_id.id,
                "default_vehicle_id": self.vehicle_id.id,
                "default_department_id": self.department_id.id,
                "default_responsible_id": self.responsible_id.id,
                "default_backup_id": self.backup_id.id,
            },
        }

    def _close_previous_version(self):
        self.ensure_one()
        previous = self.previous_id.sudo()
        previous.activity_ids.action_feedback(
            feedback=self.env._("Document renewed.")
        )
        previous.write({"state": "renewed", "renewal_started_on": False})
        previous.message_post(
            body=Markup("%s %s") % (
                self.env._("Renewed by"),
                self._get_html_link(),
            )
        )

    # ------------------------------------------------------------------
    # Documents app filing
    # ------------------------------------------------------------------

    def _documents_child_folder(self, parent, name):
        self.ensure_one()
        Document = self.env["documents.document"].sudo()
        folder = Document.search(
            [
                ("type", "=", "folder"),
                ("folder_id", "=", parent.id if parent else False),
                ("name", "=", name),
            ],
            limit=1,
        )
        if folder:
            return folder
        vals = {
            "name": name,
            "type": "folder",
            "folder_id": parent.id if parent else False,
            "company_id": self.company_id.id,
        }
        if "access_internal" in Document._fields:
            vals["access_internal"] = "none"
        return Document.create(vals)

    def _get_compliance_folder(self):
        """Company / Legal / Compliance / <Document Type>, restricted folders."""
        self.ensure_one()
        Document = self.env["documents.document"].sudo()
        company = self.company_id
        root = Document.search(
            [
                ("type", "=", "folder"),
                ("folder_id", "=", False),
                ("name", "=", company.name),
            ],
            limit=1,
        ) or Document.create({
            "name": company.name,
            "type": "folder",
            "folder_id": False,
            "company_id": company.id,
        })
        legal = Document.search(
            [("type", "=", "folder"), ("folder_id", "=", root.id), ("name", "=", "Legal")],
            limit=1,
        ) or Document.create({
            "name": "Legal",
            "type": "folder",
            "folder_id": root.id,
            "company_id": company.id,
        })
        compliance = self._documents_child_folder(legal, "Compliance")
        type_name = self.type_id.with_context(lang="en_US").name
        return self._documents_child_folder(compliance, type_name)

    def _get_file_attachment(self):
        self.ensure_one()
        return self.env["ir.attachment"].sudo().search(
            [
                ("res_model", "=", self._name),
                ("res_field", "=", "document_file"),
                ("res_id", "=", self.id),
            ],
            limit=1,
        )

    def _sync_to_documents(self):
        """Copy the uploaded file into the Documents app.

        A detached attachment copy is used because the Binary field attachment is
        overwritten in place on re-upload; each upload becomes its own Documents file.
        """
        Document = self.env["documents.document"].sudo().with_context(bin_size=False)
        for doc in self:
            attachment = doc._get_file_attachment().with_context(bin_size=False)
            if not attachment or not attachment.datas:
                continue
            folder = doc._get_compliance_folder()
            file_name = doc.document_filename or attachment.name or doc.name
            documents_attachment = attachment.with_context(
                no_document=True, bin_size=False
            ).copy({
                "name": file_name,
                "res_model": False,
                "res_id": False,
                "res_field": False,
            })
            vals = {
                "name": file_name,
                "type": "binary",
                "folder_id": folder.id,
                "attachment_id": documents_attachment.id,
                "company_id": doc.company_id.id,
            }
            if "access_internal" in Document._fields:
                vals["access_internal"] = "none"
            if "access_via_link" in Document._fields:
                vals["access_via_link"] = "none"
            documents_file = Document.create(vals)
            documents_file.flush_recordset()
            super(ComplianceDocument, doc).write({"documents_document_id": documents_file.id})

    # ------------------------------------------------------------------
    # Access groups
    # ------------------------------------------------------------------

    def _assign_compliance_groups(self):
        """Add owners and department managers to their compliance groups.

        Only adds; groups are never removed automatically.
        """
        owner_group = self.env.ref(GROUP_OWNER, raise_if_not_found=False)
        manager_group = self.env.ref(GROUP_DEPT_MANAGER, raise_if_not_found=False)
        if not owner_group or not manager_group:
            return
        owners = (self.mapped("responsible_user_id") | self.mapped("backup_user_id")).filtered(
            lambda u: not u.share and not u.has_group(GROUP_OWNER)
        )
        if owners:
            owner_group.sudo().write({"user_ids": [Command.link(u.id) for u in owners]})
        managers = self.mapped("department_manager_user_id").filtered(
            lambda u: not u.share and not u.has_group(GROUP_DEPT_MANAGER)
        )
        if managers:
            manager_group.sudo().write({"user_ids": [Command.link(u.id) for u in managers]})

    # ------------------------------------------------------------------
    # Notifications
    # ------------------------------------------------------------------

    def _escalation_users(self, target):
        self.ensure_one()
        users = self.env["res.users"]
        if target in ("dept_manager", "both"):
            users |= self.department_manager_user_id
        if target in ("gm", "both"):
            users |= self.company_id.compliance_gm_user_id
        return users

    def _owner_users(self):
        self.ensure_one()
        return self.responsible_user_id | self.backup_user_id | self.type_id.extra_user_ids

    def _notify_users(self, users, subject, message, kind):
        self.ensure_one()
        partners = users.filtered(lambda u: u and not u.share).mapped("partner_id")
        if not partners:
            _logger.info("Compliance document %s: no recipients for '%s'", self.id, subject)
            return
        self.message_post(
            subject=subject,
            body=Markup("<p>%s</p>") % message,
            partner_ids=partners.ids,
            subtype_xmlid="mail.mt_comment",
        )
        self.env["compliance.notification.log"].sudo().create({
            "document_id": self.id,
            "kind": kind,
            "recipient_count": len(partners),
        })

    def _message_values(self, today):
        self.ensure_one()
        left = (self.expiry_date - today).days
        return {
            "name": self.name,
            "type": self.type_id.name,
            "company": self.company_id.name,
            "date": fields.Date.to_string(self.expiry_date),
            "days": abs(left),
            "responsible": self.responsible_id.name or "",
        }

    def _ensure_renewal_activity(self):
        self.ensure_one()
        if not self.responsible_user_id or self.renewal_activity_id.exists():
            return
        today = fields.Date.context_today(self)
        activity = self.activity_schedule(
            "mail.mail_activity_data_todo",
            date_deadline=max(today, self.expiry_date),
            summary=self.env._("Renew %(name)s", name=self.name),
            user_id=self.responsible_user_id.id,
        )
        super(ComplianceDocument, self).write({"renewal_activity_id": activity.id})

    def _process_notifications(self, today):
        self.ensure_one()
        if not self.expiry_date:
            return
        doc_type = self.type_id
        left = (self.expiry_date - today).days
        values = self._message_values(today)

        if self.state not in ("renewal", "renewed") and left >= 0:
            sent = {int(x) for x in (self.reminder_sent or "").split(",") if x.strip().isdigit()}
            crossed = [d for d in doc_type._get_reminder_days() if left <= d and d not in sent]
            if crossed:
                self._notify_users(
                    self._owner_users(),
                    self.env._("Reminder: %(name)s expires in %(days)s days", **values),
                    self.env._(
                        "%(name)s (%(type)s, %(company)s) expires on %(date)s, "
                        "%(days)s days from today. Please start the renewal.",
                        **values,
                    ),
                    "reminder",
                )
                self._ensure_renewal_activity()
                sent.update(crossed)
                super(ComplianceDocument, self).write({
                    "reminder_sent": ",".join(str(d) for d in sorted(sent, reverse=True)),
                })

            for level in (1, 2):
                target = doc_type[f"escalation{level}_target"]
                if target == "none" or self[f"escalation{level}_sent_on"]:
                    continue
                if left > doc_type[f"escalation{level}_days"]:
                    continue
                users = (
                    self._escalation_users(target)
                    | self.company_id.compliance_manager_user_id
                    | doc_type.extra_user_ids
                )
                self._notify_users(
                    users,
                    self.env._("Escalation: %(name)s expires in %(days)s days", **values),
                    self.env._(
                        "%(name)s (%(type)s, %(company)s) expires on %(date)s, "
                        "%(days)s days from today, and the renewal has not started. "
                        "Responsible employee: %(responsible)s.",
                        **values,
                    ),
                    "escalation",
                )
                super(ComplianceDocument, self).write({f"escalation{level}_sent_on": today})

        if left < 0 and self.state != "renewed" and self.expired_alert_on != today:
            users = (
                self._escalation_users(doc_type.expired_target)
                | self.company_id.compliance_manager_user_id
                | self._owner_users()
            )
            self._notify_users(
                users,
                self.env._("Expired: %(name)s", **values),
                self.env._(
                    "%(name)s (%(type)s, %(company)s) expired on %(date)s, "
                    "%(days)s days ago. Responsible employee: %(responsible)s.",
                    **values,
                ),
                "expired",
            )
            super(ComplianceDocument, self).write({"expired_alert_on": today})

    # ------------------------------------------------------------------
    # Crons
    # ------------------------------------------------------------------

    @api.model
    def _cron_process_expiries(self):
        today = fields.Date.context_today(self)
        docs = self.search([("state", "!=", "renewed")])
        docs._refresh_state()
        docs._assign_compliance_groups()
        for doc in docs:
            try:
                with self.env.cr.savepoint():
                    doc._process_notifications(today)
            except Exception:
                _logger.exception("Compliance reminder failed for document %s", doc.id)

    @api.model
    def _cron_weekly_digest(self):
        today = fields.Date.context_today(self)
        state_labels = dict(self._fields["state"]._description_selection(self.env))
        for company in self.env["res.company"].search([]):
            users = company.compliance_gm_user_id | company.compliance_manager_user_id
            emails = [u.email for u in users if u.email]
            if not emails:
                continue
            docs = self.search(
                [
                    ("company_id", "=", company.id),
                    ("state", "in", ("expiring", "expired", "renewal")),
                ],
                order="expiry_date",
            )
            if not docs:
                continue
            rows = Markup("").join(
                Markup(
                    "<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>"
                ) % (
                    doc.name,
                    doc.type_id.name,
                    fields.Date.to_string(doc.expiry_date) if doc.expiry_date else "",
                    (doc.expiry_date - today).days if doc.expiry_date else "",
                    state_labels.get(doc.state, doc.state),
                    doc.responsible_id.name or "",
                )
                for doc in docs
            )
            header = Markup(
                "<tr><th>%s</th><th>%s</th><th>%s</th><th>%s</th><th>%s</th><th>%s</th></tr>"
            ) % (
                self.env._("Document"),
                self.env._("Type"),
                self.env._("Expiry Date"),
                self.env._("Days Left"),
                self.env._("Status"),
                self.env._("Responsible"),
            )
            body = Markup(
                '<p>%s</p><table border="1" cellpadding="4" style="border-collapse:collapse">%s%s</table>'
            ) % (
                self.env._(
                    "Documents that are expiring soon, expired or under renewal for %(company)s:",
                    company=company.name,
                ),
                header,
                rows,
            )
            self.env["mail.mail"].sudo().create({
                "subject": self.env._(
                    "Weekly compliance summary: %(company)s", company=company.name
                ),
                "body_html": str(body),
                "email_to": ",".join(emails),
                "auto_delete": True,
            })

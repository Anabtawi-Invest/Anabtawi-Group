# -*- coding: utf-8 -*-
import logging

from odoo import api, fields, models

from .compliance_document_type import SYNC_KEY

_logger = logging.getLogger(__name__)

# Profile line fields mirrored onto the Compliance document. The probation start
# date is included because it recomputes the expiry date without a normal write.
COMPLIANCE_SYNC_FIELDS = {
    "employee_id",
    "document_type_id",
    "expiry_date",
    "probation_start_date",
    "document_file",
    "document_filename",
    "file_location",
}


class HrHealthEmployeeDocument(models.Model):
    _inherit = "hr.health.employee.document"

    compliance_document_ids = fields.One2many(
        "compliance.document",
        "employee_document_id",
        string="Compliance Documents",
    )
    compliance_document_id = fields.Many2one(
        "compliance.document",
        string="Compliance Record",
        compute="_compute_compliance_document",
        compute_sudo=True,
    )
    compliance_state = fields.Selection(
        related="compliance_document_id.state",
        string="Compliance Status",
    )

    @api.depends("compliance_document_ids.state", "compliance_document_ids.active")
    def _compute_compliance_document(self):
        for line in self:
            line.compliance_document_id = line._get_current_compliance_document()

    def _get_current_compliance_document(self):
        self.ensure_one()
        if not isinstance(self.id, int):
            return self.env["compliance.document"]
        return self.env["compliance.document"].sudo().with_context(active_test=False).search(
            [("employee_document_id", "=", self.id), ("state", "!=", "renewed")],
            order="id desc",
            limit=1,
        )

    # ------------------------------------------------------------------
    # CRUD
    # ------------------------------------------------------------------

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        if not self.env.context.get(SYNC_KEY):
            lines._sync_to_compliance()
        return lines

    def write(self, vals):
        res = super().write(vals)
        if not self.env.context.get(SYNC_KEY) and COMPLIANCE_SYNC_FIELDS & set(vals):
            self._sync_to_compliance()
        return res

    def unlink(self):
        """Removing a profile line archives its Compliance records; nothing is deleted."""
        docs = self.sudo().with_context(active_test=False).compliance_document_ids
        for doc in docs.filtered("active"):
            doc.message_post(body=self.env._(
                "The line on the employee profile was removed, so this document was archived."
            ))
        docs.with_context(**{SYNC_KEY: True}).write({"active": False})
        return super().unlink()

    # ------------------------------------------------------------------
    # Compliance link
    # ------------------------------------------------------------------

    def _sync_to_compliance(self):
        """Create or update the current Compliance document of each line."""
        Document = (
            self.env["compliance.document"]
            .sudo()
            .with_context(**{SYNC_KEY: True})
        )
        for line in self:
            if not line.employee_id or not line.document_type_id:
                continue
            compliance_type = line.document_type_id._get_compliance_type()
            doc = line._get_current_compliance_document()
            vals = {
                "type_id": compliance_type.id,
                "employee_id": line.employee_id.id,
                "expiry_date": line.expiry_date,
                "file_location": line.file_location or False,
            }
            if doc:
                vals = {
                    key: value
                    for key, value in vals.items()
                    if (doc[key].id if isinstance(doc[key], models.BaseModel) else doc[key])
                    != value
                }
            attachment = line._get_document_file_attachment()
            doc_attachment = doc._get_file_attachment() if doc else False
            if attachment and (
                not doc_attachment or doc_attachment.checksum != attachment.checksum
            ):
                vals["document_file"] = line.with_context(bin_size=False).document_file
                vals["document_filename"] = line.document_filename or attachment.name
            if doc:
                if vals:
                    doc.write(vals)
                continue
            employee = line.employee_id
            Document.create(dict(
                vals,
                name=Document._employee_document_name(compliance_type, employee),
                company_id=(employee.company_id or self.env.company).id,
                employee_document_id=line.id,
                active=employee.active,
            ))

    @api.model
    def _compliance_backfill(self, dry_run=True):
        """Create Compliance records for existing profile lines of active employees.

        Lines that already have a Compliance record are skipped, so it is safe to
        run more than once. Returns a summary per company.
        """
        today = fields.Date.context_today(self)
        lines = self.sudo().with_context(active_test=False).search([
            ("compliance_document_ids", "=", False),
            ("employee_id.active", "=", True),
        ])
        summary = {}
        for line in lines:
            company = line.employee_id.company_id
            row = summary.setdefault(company.name or "-", {
                "lines": 0,
                "with_file": 0,
                "no_expiry": 0,
                "expired": 0,
                "expiring_90_days": 0,
                "no_hr_responsible": 0,
            })
            row["lines"] += 1
            if line.document_file:
                row["with_file"] += 1
            if not line.expiry_date:
                row["no_expiry"] += 1
            elif line.expiry_date < today:
                row["expired"] += 1
            elif (line.expiry_date - today).days <= 90:
                row["expiring_90_days"] += 1
            if not company.compliance_hr_responsible_id:
                row["no_hr_responsible"] += 1
        if not dry_run:
            for start in range(0, len(lines), 200):
                batch = lines[start:start + 200]
                batch._sync_to_compliance()
                self.env.cr.commit()
                _logger.info("Compliance backfill: %s / %s lines", start + len(batch), len(lines))
        return summary

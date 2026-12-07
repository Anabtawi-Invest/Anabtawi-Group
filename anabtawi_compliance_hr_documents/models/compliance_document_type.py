# -*- coding: utf-8 -*-
from odoo import api, fields, models

# Set while one side of the employee-document link writes the other, so the
# write is not mirrored back.
SYNC_KEY = "compliance_hr_sync"


class ComplianceDocumentType(models.Model):
    _inherit = "compliance.document.type"

    category = fields.Selection(
        selection_add=[("employee", "Employee Documents")],
        ondelete={"employee": "set default"},
    )
    hr_document_type_id = fields.Many2one(
        "hr.health.document.type",
        string="Employee Document Type",
        ondelete="set null",
        copy=False,
        help="The matching document type on the employee profile Documents tab.",
    )

    _hr_document_type_uniq = models.Constraint(
        "UNIQUE(hr_document_type_id)",
        "Each employee document type can be linked to one compliance type only.",
    )

    @api.model_create_multi
    def create(self, vals_list):
        doc_types = super().create(vals_list)
        if not self.env.context.get(SYNC_KEY):
            doc_types._ensure_hr_document_type()
        return doc_types

    def write(self, vals):
        res = super().write(vals)
        if not self.env.context.get(SYNC_KEY) and "category" in vals:
            self._ensure_hr_document_type()
        return res

    def _ensure_hr_document_type(self):
        """Employee Documents types need a twin on the employee profile."""
        HrType = self.env["hr.health.document.type"].sudo().with_context(**{SYNC_KEY: True})
        for doc_type in self.filtered(
            lambda t: t.category == "employee" and not t.hr_document_type_id
        ):
            hr_type = HrType.create({
                "name": doc_type.with_context(lang="en_US").name,
                "sequence": doc_type.sequence,
            })
            doc_type.sudo().with_context(**{SYNC_KEY: True}).write(
                {"hr_document_type_id": hr_type.id}
            )

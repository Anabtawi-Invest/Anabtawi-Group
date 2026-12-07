# -*- coding: utf-8 -*-
from odoo import api, fields, models
from odoo.exceptions import ValidationError

from .compliance_document_type import SYNC_KEY

# Compliance fields mirrored onto the employee profile line.
LINE_SYNC_FIELDS = {
    "employee_id",
    "type_id",
    "expiry_date",
    "document_file",
    "document_filename",
    "file_location",
}


class ComplianceDocument(models.Model):
    _inherit = "compliance.document"

    # Employee documents take these from the employee and the company settings.
    department_id = fields.Many2one(required=False)
    responsible_id = fields.Many2one(required=False)

    employee_id = fields.Many2one(
        "hr.employee",
        string="Employee",
        tracking=True,
        index=True,
        domain="[('company_id', 'in', [company_id, False])]",
        help="Set for personal employee documents. They are kept in sync with the "
        "Documents tab of the employee profile.",
    )
    employee_document_id = fields.Many2one(
        "hr.health.employee.document",
        string="Employee Profile Line",
        readonly=True,
        copy=False,
        index=True,
        ondelete="set null",
    )
    file_location = fields.Char(string="File Location", tracking=True)

    @api.constrains("employee_id", "type_id", "department_id", "responsible_id")
    def _check_employee_document(self):
        for doc in self:
            if doc.employee_id:
                if not doc.type_id.hr_document_type_id:
                    raise ValidationError(self.env._(
                        "%(type)s is not an employee document type. Choose a type from "
                        "the Employee Documents category.",
                        type=doc.type_id.name,
                    ))
            elif not doc.department_id or not doc.responsible_id:
                raise ValidationError(self.env._(
                    "Responsible Department and Responsible Employee are required."
                ))

    @api.onchange("employee_id")
    def _onchange_employee_id(self):
        employee = self.employee_id
        if not employee:
            return
        if employee.company_id:
            self.company_id = employee.company_id
        self.department_id = employee.department_id
        if not self.responsible_id:
            self.responsible_id = self.company_id.compliance_hr_responsible_id
        if self.type_id and not self.type_id.hr_document_type_id:
            self.type_id = False

    @api.onchange("employee_id", "type_id")
    def _onchange_employee_document_name(self):
        if self.employee_id and self.type_id and not self.name:
            self.name = self._employee_document_name(self.type_id, self.employee_id)

    @api.model
    def _employee_document_name(self, doc_type, employee):
        return f"{doc_type.name} - {employee.name}"

    # ------------------------------------------------------------------
    # CRUD
    # ------------------------------------------------------------------

    @api.model_create_multi
    def create(self, vals_list):
        Employee = self.env["hr.employee"].sudo()
        for vals in vals_list:
            if not vals.get("employee_id"):
                continue
            employee = Employee.browse(vals["employee_id"])
            if not vals.get("company_id") and employee.company_id:
                vals["company_id"] = employee.company_id.id
            company = self.env["res.company"].browse(
                vals.get("company_id") or self.env.company.id
            )
            if not vals.get("department_id"):
                vals["department_id"] = employee.department_id.id or False
            if not vals.get("responsible_id"):
                vals["responsible_id"] = company.compliance_hr_responsible_id.id or False
        docs = super().create(vals_list)
        if not self.env.context.get(SYNC_KEY):
            docs.filtered("employee_id")._push_to_employee_line()
        return docs

    def write(self, vals):
        res = super().write(vals)
        if not self.env.context.get(SYNC_KEY) and LINE_SYNC_FIELDS & set(vals):
            self.filtered(
                lambda d: d.employee_id and d.state != "renewed"
            )._push_to_employee_line()
        return res

    def action_renew(self):
        action = super().action_renew()
        if self.employee_id:
            action["context"].update({
                "default_employee_id": self.employee_id.id,
                "default_file_location": self.file_location,
            })
        return action

    # ------------------------------------------------------------------
    # Files
    # ------------------------------------------------------------------

    def _sync_to_documents(self):
        """Employee documents are filed by their profile line, under Employee / Documents."""
        return super(ComplianceDocument, self.filtered(lambda d: not d.employee_id))._sync_to_documents()

    # ------------------------------------------------------------------
    # Employee profile link
    # ------------------------------------------------------------------

    def _push_to_employee_line(self):
        """Create or update the employee profile line from this document."""
        Line = (
            self.env["hr.health.employee.document"]
            .sudo()
            .with_context(skip_probation_expiry_sync=True, **{SYNC_KEY: True})
        )
        for doc in self:
            hr_type = doc.type_id.hr_document_type_id
            if not doc.employee_id or not hr_type:
                continue
            line = doc.employee_document_id
            if not line or line.employee_id != doc.employee_id or line.document_type_id != hr_type:
                line = Line.search(
                    [
                        ("employee_id", "=", doc.employee_id.id),
                        ("document_type_id", "=", hr_type.id),
                    ],
                    limit=1,
                )
            vals = {
                "expiry_date": doc.expiry_date,
                "file_location": doc.file_location,
            }
            attachment = doc._get_file_attachment()
            line_attachment = line._get_document_file_attachment() if line else False
            if attachment and (
                not line_attachment or line_attachment.checksum != attachment.checksum
            ):
                vals["document_file"] = doc.with_context(bin_size=False).document_file
                vals["document_filename"] = doc.document_filename or attachment.name
            if line:
                line.write(vals)
            else:
                line = Line.create(dict(
                    vals,
                    employee_id=doc.employee_id.id,
                    document_type_id=hr_type.id,
                ))
            if doc.employee_document_id != line:
                super(ComplianceDocument, doc).write({"employee_document_id": line.id})

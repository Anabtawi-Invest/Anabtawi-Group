# -*- coding: utf-8 -*-
from odoo import models


class HrPayslip(models.Model):
    _inherit = "hr.payslip"

    def _anabtawi_resolve_payroll_folder(self):
        """Preferred Documents folder for this payslip: employee / Payroll."""
        self.ensure_one()
        if not self.employee_id:
            return self.env["documents.document"]
        return self.employee_id._anabtawi_get_payroll_folder()

    def _anabtawi_file_payslip_documents(self):
        """Move any Documents linked to these payslips into employee Payroll."""
        Document = self.env["documents.document"].sudo().with_context(active_test=False)
        for slip in self:
            payroll = slip._anabtawi_resolve_payroll_folder()
            if not payroll:
                continue
            docs = Document.search(
                [
                    ("type", "!=", "folder"),
                    ("res_model", "=", "hr.payslip"),
                    ("res_id", "=", slip.id),
                ]
            )
            to_move = docs.filtered(lambda d: d.folder_id.id != payroll.id)
            if to_move:
                to_move.with_context(anabtawi_skip_payslip_reroute=True).write(
                    {
                        "folder_id": payroll.id,
                        "company_id": slip.company_id.id if slip.company_id else False,
                    }
                )

    def _get_document_folder(self):
        """Override documents_hr_payroll folder picker when present."""
        folder = self._anabtawi_resolve_payroll_folder()
        if folder:
            return folder
        parent = super()
        if hasattr(parent, "_get_document_folder"):
            return parent._get_document_folder()
        return self.env["documents.document"]

    def action_payslip_done(self):
        res = super().action_payslip_done()
        self._anabtawi_file_payslip_documents()
        return res

    def action_payslip_paid(self):
        # Some flows generate/attach PDF on paid rather than done.
        res = super().action_payslip_paid()
        self._anabtawi_file_payslip_documents()
        return res

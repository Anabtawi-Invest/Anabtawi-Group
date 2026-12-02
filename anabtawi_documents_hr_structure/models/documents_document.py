# -*- coding: utf-8 -*-
from odoo import api, models


class DocumentsDocument(models.Model):
    _inherit = "documents.document"

    def _anabtawi_reroute_payslip_documents(self):
        """Force payslip binaries into the employee Payroll folder."""
        if self.env.context.get("anabtawi_skip_payslip_reroute"):
            return
        Payslip = self.env["hr.payslip"].sudo().with_context(active_test=False)
        for doc in self:
            if doc.type == "folder":
                continue
            if doc.res_model != "hr.payslip" or not doc.res_id:
                continue
            slip = Payslip.browse(doc.res_id)
            if not slip.exists() or not slip.employee_id:
                continue
            payroll = slip.employee_id._anabtawi_get_payroll_folder()
            if not payroll or doc.folder_id.id == payroll.id:
                continue
            doc.with_context(anabtawi_skip_payslip_reroute=True).write(
                {
                    "folder_id": payroll.id,
                    "company_id": slip.employee_id.company_id.id
                    if slip.employee_id.company_id
                    else False,
                }
            )

    @api.model_create_multi
    def create(self, vals_list):
        docs = super().create(vals_list)
        docs._anabtawi_reroute_payslip_documents()
        return docs

    def write(self, vals):
        res = super().write(vals)
        if any(k in vals for k in ("res_model", "res_id", "folder_id", "attachment_id")):
            self._anabtawi_reroute_payslip_documents()
        return res

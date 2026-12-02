# -*- coding: utf-8 -*-
from odoo import models


class HrHealthEmployeeDocument(models.Model):
    _inherit = "hr.health.employee.document"

    def _ensure_employee_documents_folder(self):
        """File profile-tab uploads into Employee → Documents (not folder root)."""
        self.ensure_one()
        employee = self.employee_id
        if not employee:
            return self.env["documents.document"]
        company = employee.company_id
        if (
            not company
            or "documents_hr_settings" not in company._fields
            or not company.documents_hr_settings
            or not company.documents_employee_folder_id
        ):
            return self.env["documents.document"]
        return employee._anabtawi_get_documents_folder()

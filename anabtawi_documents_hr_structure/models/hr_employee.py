# -*- coding: utf-8 -*-
from odoo import api, models

UNASSIGNED_DEPT_FOLDER = "بدون قسم"
PAYROLL_FOLDER = "Payroll"
DOCUMENTS_FOLDER = "Documents"


class HrEmployee(models.Model):
    _inherit = "hr.employee"

    # ------------------------------------------------------------------
    # Folder helpers
    # ------------------------------------------------------------------

    def _anabtawi_dept_chain(self, dept):
        chain, seen, current = [], set(), dept
        while current and current.id not in seen:
            seen.add(current.id)
            chain.append(current)
            current = current.parent_id
        chain.reverse()
        return chain

    def _anabtawi_ensure_child_folder(self, parent, name, company):
        """Create or reuse a folder named ``name`` under ``parent``."""
        Document = self.env["documents.document"].sudo()
        name = (name or "").strip()
        if not parent or not name:
            return Document
        existing = Document.search(
            [
                ("type", "=", "folder"),
                ("folder_id", "=", parent.id),
                ("name", "=", name),
            ],
            limit=1,
        )
        if existing:
            return existing
        return Document.create(
            {
                "name": name,
                "type": "folder",
                "folder_id": parent.id,
                "company_id": company.id if company else False,
            }
        )

    def _anabtawi_get_department_parent_folder(self):
        """Return Company Employees → dept chain (or بدون قسم) for this employee."""
        self.ensure_one()
        Document = self.env["documents.document"]
        company = self.company_id
        if not company or "documents_employee_folder_id" not in company._fields:
            return Document
        root = company.documents_employee_folder_id
        if not root:
            return Document

        dept = self.department_id
        foreign = bool(dept and dept.company_id and dept.company_id != company)
        if not dept or foreign:
            return self._anabtawi_ensure_child_folder(root, UNASSIGNED_DEPT_FOLDER, company)

        parent = root
        for node in self._anabtawi_dept_chain(dept):
            parent = self._anabtawi_ensure_child_folder(parent, node.name, company)
        return parent

    def _anabtawi_ensure_payroll_documents_folders(self):
        """Ensure Payroll + Documents exist under each employee folder."""
        for emp in self:
            folder = emp.hr_employee_folder_id
            if not folder:
                continue
            emp._anabtawi_ensure_child_folder(folder, PAYROLL_FOLDER, emp.company_id)
            emp._anabtawi_ensure_child_folder(folder, DOCUMENTS_FOLDER, emp.company_id)

    def _anabtawi_place_employee_folder(self):
        """Move linked employee folder under the department tree; ensure subfolders."""
        for emp in self:
            folder = emp.hr_employee_folder_id
            if not folder:
                continue
            target = emp._anabtawi_get_department_parent_folder()
            if target and folder.folder_id.id != target.id:
                vals = {"folder_id": target.id}
                if emp.company_id:
                    vals["company_id"] = emp.company_id.id
                folder.sudo().write(vals)
            emp._anabtawi_ensure_payroll_documents_folders()

    def _anabtawi_get_payroll_folder(self):
        """Return (and create if needed) this employee's Payroll folder."""
        self.ensure_one()
        Document = self.env["documents.document"]
        if not self.hr_employee_folder_id and hasattr(self, "_generate_employee_documents_folders"):
            self._generate_employee_documents_folders()
        folder = self.hr_employee_folder_id
        if not folder:
            return Document
        self._anabtawi_place_employee_folder()
        return self._anabtawi_ensure_child_folder(folder, PAYROLL_FOLDER, self.company_id)

    def _anabtawi_get_documents_folder(self):
        """Return (and create if needed) this employee's Documents folder."""
        self.ensure_one()
        Document = self.env["documents.document"]
        if not self.hr_employee_folder_id and hasattr(self, "_generate_employee_documents_folders"):
            self._generate_employee_documents_folders()
        folder = self.hr_employee_folder_id
        if not folder:
            return Document
        self._anabtawi_place_employee_folder()
        return self._anabtawi_ensure_child_folder(folder, DOCUMENTS_FOLDER, self.company_id)

    # ------------------------------------------------------------------
    # Hooks into documents_hr
    # ------------------------------------------------------------------

    def _generate_employee_documents_folders(self):
        res = super()._generate_employee_documents_folders()
        self._anabtawi_place_employee_folder()
        return res

    def write(self, vals):
        res = super().write(vals)
        touch = any(k in vals for k in ("department_id", "company_id", "name"))
        if touch:
            to_place = self.filtered("hr_employee_folder_id")
            if to_place:
                to_place._anabtawi_place_employee_folder()
            if "name" in vals:
                for emp in self:
                    folder = emp.hr_employee_folder_id
                    if folder and folder.name != emp.name:
                        folder.sudo().write({"name": emp.name})
        return res

    @api.model_create_multi
    def create(self, vals_list):
        employees = super().create(vals_list)
        # Folder generation may already have run from documents_hr create hooks.
        employees.filtered("hr_employee_folder_id")._anabtawi_place_employee_folder()
        return employees

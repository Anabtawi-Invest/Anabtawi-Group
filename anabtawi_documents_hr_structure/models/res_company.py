# -*- coding: utf-8 -*-
from odoo import api, models

# Workspaces created under each company root folder.
COMPANY_WORKSPACES = (
    "Employees",
    "Finance",
    "Fleet",
    "Legal",
    "Projects",
    "Sign",
)

# res.company File Centralization fields -> workspace name under the company root.
# Missing fields (module not installed) are skipped automatically.
DOCUMENTS_FIELD_MAP = {
    "documents_employee_folder_id": "Employees",
    "documents_fleet_folder": "Fleet",
    "documents_project_folder_id": "Projects",
    "documents_sign_folder": "Sign",
    "documents_sign_folder_id": "Sign",
    "documents_legal_folder": "Legal",
    "documents_legal_folder_id": "Legal",
    "documents_account_folder": "Finance",
    "documents_account_folder_id": "Finance",
    "documents_finance_folder": "Finance",
    "documents_finance_folder_id": "Finance",
    "documents_product_folder": "Products",
    "documents_product_folder_id": "Products",
    "documents_approvals_folder": "Approvals",
    "documents_approvals_folder_id": "Approvals",
}

# Extra workspaces only created when a matching centralization field exists.
OPTIONAL_WORKSPACES = ("Products", "Approvals")

ENABLE_FLAGS = (
    "documents_hr_settings",
    "documents_fleet_settings",
    "documents_project_settings",
    "documents_sign_settings",
    "documents_product_settings",
    "documents_approvals_settings",
)


class ResCompany(models.Model):
    _inherit = "res.company"

    def _anabtawi_documents_field_map(self):
        return {
            fname: ws
            for fname, ws in DOCUMENTS_FIELD_MAP.items()
            if fname in self._fields
        }

    def _anabtawi_ensure_child_folder(self, parent, name):
        self.ensure_one()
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
                "company_id": self.id,
            }
        )

    def _anabtawi_get_or_create_company_root(self):
        """Top-level folder named like the company (Company → …)."""
        self.ensure_one()
        Document = self.env["documents.document"].sudo()
        root = Document.search(
            [
                ("type", "=", "folder"),
                ("folder_id", "=", False),
                ("name", "=", self.name),
            ],
            limit=1,
        )
        if root:
            if not root.company_id:
                root.write({"company_id": self.id})
            return root
        return Document.create(
            {
                "name": self.name,
                "type": "folder",
                "folder_id": False,
                "company_id": self.id,
            }
        )

    def _anabtawi_ensure_document_workspaces(self):
        """Create company workspaces and point File Centralization at them.

        Safe to call repeatedly. Skips fields from apps that are not installed.
        Does not touch worker_payroll_folder_id (payslips go to employee Payroll
        via hr.payslip / documents.document hooks).
        """
        for company in self:
            root = company._anabtawi_get_or_create_company_root()
            field_map = company._anabtawi_documents_field_map()
            needed = set(COMPANY_WORKSPACES)
            needed.update(
                ws for ws in OPTIONAL_WORKSPACES if ws in field_map.values()
            )
            workspaces = {
                name: company._anabtawi_ensure_child_folder(root, name)
                for name in needed
            }

            vals = {}
            for fname, ws_name in field_map.items():
                target = workspaces.get(ws_name) or company._anabtawi_ensure_child_folder(
                    root, ws_name
                )
                current = company[fname]
                if not current or current.id != target.id:
                    vals[fname] = target.id

            for flag in ENABLE_FLAGS:
                if flag in company._fields and not company[flag]:
                    vals[flag] = True

            if vals:
                company.with_context(anabtawi_skip_docs_structure=True).write(vals)

    @api.model
    def _anabtawi_ensure_all_document_workspaces(self):
        return self.search([])._anabtawi_ensure_document_workspaces()

    @api.model_create_multi
    def create(self, vals_list):
        companies = super().create(vals_list)
        companies._anabtawi_ensure_document_workspaces()
        return companies

    def write(self, vals):
        res = super().write(vals)
        if self.env.context.get("anabtawi_skip_docs_structure"):
            return res
        # When another module (or Settings UI) changes a centralization folder,
        # snap it back under this company's workspace tree.
        touched = set(vals) & set(DOCUMENTS_FIELD_MAP)
        if touched or "name" in vals:
            self._anabtawi_ensure_document_workspaces()
        return res

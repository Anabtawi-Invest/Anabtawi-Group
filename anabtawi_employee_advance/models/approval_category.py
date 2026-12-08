# -*- coding: utf-8 -*-
from odoo import api, fields, models


class ApprovalCategory(models.Model):
    _inherit = "approval.category"

    approval_type = fields.Selection(
        selection_add=[("employee_advance", "Loan")],
        ondelete={"employee_advance": "set null"},
    )
    hr_responsible_approval = fields.Boolean(
        string="HR Responsible",
        help="When enabled, the employee's HR Responsible (from the employee "
             "profile) is added as the last required approver on requests for "
             "this approval type.",
    )

    @api.onchange("approval_type")
    def _onchange_approval_type_employee_advance(self):
        if self.approval_type == "employee_advance":
            self.has_partner = "no"
            self.has_product = "no"
            self.has_quantity = "no"
            self.has_amount = "required"
            self.has_date = "no"
            self.has_period = "no"
            self.has_location = "no"
            self.has_reference = "no"
            self.has_payment_method = "no"
            self.requirer_document = "optional"

    @api.model
    def _employee_advance_category_vals(self, company):
        vals = {
            "name": "Loan",
            "approval_type": "employee_advance",
            "company_id": company.id,
            "sequence": 90,
            "description": "Employee loan request from the Employee App",
            "has_date": "no",
            "has_period": "no",
            "has_product": "no",
            "has_quantity": "no",
            "has_amount": "required",
            "has_reference": "no",
            "has_partner": "no",
            "has_payment_method": "no",
            "has_location": "no",
            "requirer_document": "optional",
            "approval_minimum": 1,
            "automated_sequence": True,
            "sequence_code": "CLN",
            "active": True,
        }
        admin = self.env.ref("base.user_admin", raise_if_not_found=False)
        if admin:
            vals["approver_ids"] = [(0, 0, {"user_id": admin.id, "required": True})]
        return vals

    @api.model
    def _ensure_employee_advance_categories(self, companies=None):
        Company = self.env["res.company"].sudo()
        companies = companies if companies is not None else Company.search([])
        Category = self.sudo()
        created = Category.browse()
        for company in companies:
            existing = Category.search(
                [
                    ("approval_type", "=", "employee_advance"),
                    ("company_id", "=", company.id),
                    ("active", "=", True),
                ],
                limit=1,
            )
            if existing:
                # Rename legacy Advance / Company Loan categories to Loan.
                updates = {}
                if existing.name in ("Employee Advance", "Advance", "Company Loan"):
                    updates["name"] = "Loan"
                if existing.description and (
                    "cash advance" in (existing.description or "").lower()
                    or "company loan" in (existing.description or "").lower()
                ):
                    updates["description"] = "Employee loan request from the Employee App"
                if updates:
                    existing.write(updates)
                continue
            created |= Category.create(self._employee_advance_category_vals(company))
        return created

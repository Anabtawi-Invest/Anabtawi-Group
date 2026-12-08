# -*- coding: utf-8 -*-
from odoo import fields, models


class HrEmployee(models.Model):
    _inherit = "hr.employee"

    pending_company_loan_ids = fields.One2many(
        "approval.request",
        "advance_employee_id",
        string="Pending Loans",
        domain=[
            ("request_status", "=", "pending"),
            ("category_id.approval_type", "=", "employee_advance"),
        ],
    )

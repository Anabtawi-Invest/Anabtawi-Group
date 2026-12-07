# -*- coding: utf-8 -*-
from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    compliance_hr_responsible_id = fields.Many2one(
        "hr.employee",
        string="HR Documents Responsible",
        help="Responsible employee for employee documents such as passports and work "
        "permits. Receives their reminders and renewal activities.",
    )

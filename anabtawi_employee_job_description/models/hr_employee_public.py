# -*- coding: utf-8 -*-
from odoo import fields, models


class HrEmployeePublic(models.Model):
    _inherit = 'hr.employee.public'

    job_position_copy_id = fields.Many2one(
        related='employee_id.job_position_copy_id',
        readonly=True,
    )
    job_description_id = fields.Many2one(
        related='employee_id.job_description_id',
        readonly=True,
    )

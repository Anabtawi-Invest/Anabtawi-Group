# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import fields, models


class HrLeaveAccrualPlan(models.Model):
    _inherit = 'hr.leave.accrual.plan'

    milestone_reference = fields.Selection([
        ('allocation', 'Allocation start date'),
        ('contract', 'Employee contract start date'),
        ('group_first_contract', 'First group contract (same name + employee number)'),
    ], string='Milestone relative to', default='allocation', required=True, export_string_translation=False,
        help='Reference date for milestone levels (e.g. "After 4 years"). '
             '"Employee contract start date" uses this employee only. '
             '"First group contract" uses the earliest contract start across all companies '
             'for employees with the same name and employee number (ended contracts included). '
             'Accrual still only credits days from the allocation start date.')

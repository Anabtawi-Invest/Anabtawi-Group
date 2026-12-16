# -*- coding: utf-8 -*-
from odoo import fields, models


class HtorMonth(models.Model):
    _name = 'htor.month'
    _description = 'HTOR Monthly Snapshot'
    _order = 'date_from'

    employee_line_id = fields.Many2one('htor.employee', required=True, ondelete='cascade', index=True)
    run_id = fields.Many2one('htor.run', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='run_id.company_id', store=True)
    employee_id = fields.Many2one(related='employee_line_id.employee_id', store=True)
    date_from = fields.Date(required=True)
    date_to = fields.Date(required=True)

    open_extra_h = fields.Float(digits=(16, 4))
    open_pto_h = fields.Float(digits=(16, 4))
    open_annual_regular_d = fields.Float(digits=(16, 4))
    open_annual_accrual_d = fields.Float(digits=(16, 4))
    earned_extra_h = fields.Float(digits=(16, 4))
    earned_pto_h = fields.Float(digits=(16, 4))
    earned_annual_accrual_d = fields.Float(digits=(16, 4))
    lateness_h = fields.Float(digits=(16, 4))
    covered_extra_h = fields.Float(digits=(16, 4))
    covered_pto_h = fields.Float(digits=(16, 4))
    covered_annual_regular_d = fields.Float(digits=(16, 4))
    covered_annual_accrual_d = fields.Float(digits=(16, 4))
    leave_annual_regular_d = fields.Float(digits=(16, 4))
    leave_annual_accrual_d = fields.Float(digits=(16, 4))
    expected_cash_h = fields.Float(digits=(16, 4))
    actual_cash_h = fields.Float(digits=(16, 4))
    expected_cash_amount = fields.Float(digits=(16, 3))
    actual_cash_amount = fields.Float(digits=(16, 3))
    comp_extra_h = fields.Float(digits=(16, 4))
    comp_pto_h = fields.Float(digits=(16, 4))
    comp_annual_regular_d = fields.Float(digits=(16, 4))
    comp_annual_accrual_d = fields.Float(digits=(16, 4))
    close_extra_h = fields.Float(digits=(16, 4))
    close_pto_h = fields.Float(digits=(16, 4))
    close_annual_regular_d = fields.Float(digits=(16, 4))
    close_annual_accrual_d = fields.Float(digits=(16, 4))

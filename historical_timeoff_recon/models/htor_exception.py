# -*- coding: utf-8 -*-
from odoo import api, fields, models, _

REVIEW_CODES = (
    'term_date_mismatch',
    'identity_confirmation',
    'accrual_plan_company_mismatch',
)


class HtorException(models.Model):
    _name = 'htor.exception'
    _description = 'HTOR Exception'
    _order = 'requires_review desc, resolved asc, id desc'

    run_id = fields.Many2one('htor.run', required=True, ondelete='cascade', index=True)
    employee_line_id = fields.Many2one('htor.employee', ondelete='cascade', index=True)
    company_id = fields.Many2one(related='run_id.company_id', store=True)
    employee_id = fields.Many2one(
        related='employee_line_id.employee_id', store=True, readonly=True)
    employee_company_id = fields.Many2one(
        related='employee_line_id.employee_company_id', store=True, readonly=True)
    code = fields.Char(required=True, index=True)
    name = fields.Char(required=True)
    blocking = fields.Boolean(default=False)
    requires_review = fields.Boolean(
        default=False, index=True,
        help='Must be explicitly resolved by a reviewer before run approval.')
    resolved = fields.Boolean(default=False, index=True)
    resolved_by = fields.Many2one('res.users', readonly=True)
    resolved_at = fields.Datetime(readonly=True)

    # Snapshot fields for the dedicated review report
    departure_date = fields.Date(
        related='employee_line_id.departure_date_system', readonly=True)
    contract_date_end = fields.Date(
        related='employee_line_id.contract_date_end', readonly=True)
    confirmed_termination_date = fields.Date(
        related='employee_line_id.termination_date', readonly=True)
    termination_override = fields.Boolean(
        related='employee_line_id.termination_override', readonly=True)
    identity_confirmed = fields.Boolean(
        related='employee_line_id.identity_confirmed', readonly=True)
    allocation_plan_id = fields.Many2one(
        related='employee_line_id.allocation_accrual_plan_id', readonly=True)
    allocation_plan_company_id = fields.Many2one(
        related='employee_line_id.allocation_accrual_plan_company_id', readonly=True)
    accrual_plan_override_id = fields.Many2one(
        related='employee_line_id.accrual_plan_override_id', readonly=True)

    def action_open_review_wizard(self):
        self.ensure_one()
        if self.code not in REVIEW_CODES:
            return False
        if self.resolved:
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': _('Already resolved'),
                    'message': _('This exception was already resolved.'),
                    'type': 'warning',
                },
            }
        return {
            'type': 'ir.actions.act_window',
            'name': _('Review Exception'),
            'res_model': 'htor.exception.review.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_exception_id': self.id,
                'default_run_id': self.run_id.id,
                'default_employee_line_id': self.employee_line_id.id,
                'default_code': self.code,
            },
        }

    def mark_resolved(self):
        self.write({
            'resolved': True,
            'resolved_by': self.env.uid,
            'resolved_at': fields.Datetime.now(),
        })

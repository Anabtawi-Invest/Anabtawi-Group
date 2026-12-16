# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import UserError

from ..models.htor_exception import REVIEW_CODES


class HtorExceptionReviewWizard(models.TransientModel):
    _name = 'htor.exception.review.wizard'
    _description = 'HTOR Exception Review Decision'

    exception_id = fields.Many2one('htor.exception', required=True, ondelete='cascade')
    run_id = fields.Many2one('htor.run', required=True)
    employee_line_id = fields.Many2one('htor.employee', required=True)
    code = fields.Char(required=True)

    # Display context (readonly snapshots)
    employee_id = fields.Many2one(related='employee_line_id.employee_id', readonly=True)
    employee_company_id = fields.Many2one(
        related='employee_line_id.employee_company_id', readonly=True)
    departure_date = fields.Date(
        related='employee_line_id.departure_date_system', readonly=True)
    contract_date_end = fields.Date(
        related='employee_line_id.contract_date_end', readonly=True)
    allocation_plan_id = fields.Many2one(
        related='employee_line_id.allocation_accrual_plan_id', readonly=True)
    allocation_plan_company_id = fields.Many2one(
        related='employee_line_id.allocation_accrual_plan_company_id', readonly=True)

    reason = fields.Text(required=True, string='Review Reason')

    # Termination decision
    confirmed_last_working_day = fields.Date(
        string='Confirmed Last Working Day',
        help='Authorized last working day used by HTOR simulation only.')

    # Identity decision
    identity_decision = fields.Selection([
        ('confirm', 'Confirm identity is correct for HTOR'),
        ('reject', 'Reject — block this employee from Apply'),
    ], string='Identity Decision')

    # Accrual plan company mismatch decision
    plan_decision = fields.Selection([
        ('use_allocation_plan', 'Use validated allocation plan (allocation company)'),
        ('use_employee_company_plan', 'Use employee-company plan'),
    ], string='Plan Decision')
    employee_company_plan_id = fields.Many2one(
        'hr.leave.accrual.plan', string='Employee Company Plan',
        compute='_compute_employee_company_plan', readonly=True)

    @api.depends('employee_line_id', 'employee_company_id')
    def _compute_employee_company_plan(self):
        Plan = self.env['hr.leave.accrual.plan'].sudo()
        for wiz in self:
            plan = Plan.browse()
            co = wiz.employee_company_id
            if co and 'company_id' in Plan._fields:
                company_plans = Plan.search([('company_id', '=', co.id)])
                preferred = company_plans.filtered(
                    lambda p: 'annual leave monthly accrual' in (p.name or '').casefold())
                plan = preferred[:1] or company_plans[:1]
            wiz.employee_company_plan_id = plan

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        exc = self.env['htor.exception'].browse(res.get('exception_id') or self.env.context.get('default_exception_id'))
        if exc:
            res.setdefault('exception_id', exc.id)
            res.setdefault('run_id', exc.run_id.id)
            res.setdefault('employee_line_id', exc.employee_line_id.id)
            res.setdefault('code', exc.code)
            if exc.code == 'term_date_mismatch' and exc.employee_line_id:
                # Prefer departure as default suggestion; reviewer must still confirm.
                res.setdefault(
                    'confirmed_last_working_day',
                    exc.employee_line_id.departure_date_system
                    or exc.employee_line_id.termination_date,
                )
        return res

    def action_apply_decision(self):
        self.ensure_one()
        if not (self.reason or '').strip():
            raise UserError(_('A reason is required for every reviewer decision.'))
        if self.exception_id.resolved:
            raise UserError(_('This exception was already resolved.'))
        if self.code not in REVIEW_CODES:
            raise UserError(_('This exception type is not handled by the review wizard.'))

        line = self.employee_line_id
        if self.code == 'term_date_mismatch':
            self._apply_termination_decision(line)
        elif self.code == 'identity_confirmation':
            self._apply_identity_decision(line)
        elif self.code == 'accrual_plan_company_mismatch':
            self._apply_plan_decision(line)
        else:
            raise UserError(_('Unsupported review code: %s') % self.code)

        self.exception_id.mark_resolved()
        # Recalculate this employee only — never writes allocations/payslips.
        line.with_context(htor_skip_run_invalidate=True).action_recalculate_one()
        return {'type': 'ir.actions.act_window_close'}

    def _log_override(self, line, field_name, original_value, new_value):
        self.env['htor.override'].with_context(htor_skip_run_invalidate=True).create({
            'run_id': line.run_id.id,
            'employee_line_id': line.id,
            'field_name': field_name,
            'original_value': original_value if original_value is not None else '',
            'new_value': new_value if new_value is not None else '',
            'reason': self.reason.strip(),
            'user_id': self.env.uid,
            'override_date': fields.Datetime.now(),
        })

    def _apply_termination_decision(self, line):
        if not self.confirmed_last_working_day:
            raise UserError(_('Confirm the actual last working day before saving.'))
        old = line.termination_date
        line.write({
            'termination_date': self.confirmed_last_working_day,
            'termination_override': True,
        })
        self._log_override(
            line,
            'termination_date',
            str(old or ''),
            str(self.confirmed_last_working_day),
        )

    def _apply_identity_decision(self, line):
        if not self.identity_decision:
            raise UserError(_('Choose an identity decision before saving.'))
        if self.identity_decision == 'confirm':
            old = bool(line.identity_confirmed)
            line.write({
                'identity_confirmed': True,
                'identity_rejected': False,
            })
            self._log_override(line, 'identity_confirmed', str(old), 'True')
        else:
            line.write({
                'identity_confirmed': False,
                'identity_rejected': True,
                'block_apply': True,
            })
            self._log_override(line, 'identity_confirmed', 'pending', 'rejected')
            self._log_override(line, 'identity_rejected', 'False', 'True')

    def _apply_plan_decision(self, line):
        if not self.plan_decision:
            raise UserError(_('Choose which accrual plan HTOR should use before saving.'))
        old = line.accrual_plan_override_id.display_name if line.accrual_plan_override_id else ''
        if self.plan_decision == 'use_allocation_plan':
            plan = line.allocation_accrual_plan_id
            if not plan:
                raise UserError(_('No validated allocation plan is available on this employee line.'))
        else:
            plan = self.employee_company_plan_id
            if not plan:
                raise UserError(_(
                    'No accrual plan found for employee company %(c)s.',
                    c=line.employee_company_id.display_name or '?',
                ))
        line.write({'accrual_plan_override_id': plan.id})
        self._log_override(
            line,
            'accrual_plan_override_id',
            old or '(auto)',
            '%s [%s]' % (plan.display_name, plan.company_id.display_name if plan.company_id else 'no company'),
        )

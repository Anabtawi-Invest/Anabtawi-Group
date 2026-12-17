# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import UserError

from ..models.htor_exception import BALANCE_REVIEW_CODES, REVIEW_CODES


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

    # Balance-review evidence (readonly from exception)
    affected_period = fields.Char(related='exception_id.affected_period', readonly=True)
    previous_value = fields.Char(related='exception_id.previous_value', readonly=True)
    current_value = fields.Char(related='exception_id.current_value', readonly=True)
    difference_value = fields.Char(related='exception_id.difference_value', readonly=True)
    evidence_json = fields.Text(related='exception_id.evidence_json', readonly=True)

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

    # PTO / Annual balance source-data decision — never auto-accept values
    balance_decision = fields.Selection([
        ('confirm_source', 'Confirm source data is correct'),
        ('reject_source', 'Reject source data as incorrect'),
        ('request_recalc', 'Request recalculation'),
    ], string='Balance / Source Decision',
       help='Does not silently change correction amounts. Invalidate Preview and require recalc.')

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
        exc = self.env['htor.exception'].browse(
            res.get('exception_id') or self.env.context.get('default_exception_id'))
        if exc:
            res.setdefault('exception_id', exc.id)
            res.setdefault('run_id', exc.run_id.id)
            res.setdefault('employee_line_id', exc.employee_line_id.id)
            res.setdefault('code', exc.code)
            if exc.code == 'term_date_mismatch' and exc.employee_line_id:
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
        # Capture before recalc — employee recalc unlinks non-balance exceptions and
        # can cascade-delete this transient wizard via exception_id ondelete.
        code = self.code
        reason = self.reason
        exception = self.exception_id
        line = self.employee_line_id
        run = self.run_id
        balance_decision = self.balance_decision
        if code not in REVIEW_CODES:
            raise UserError(_('This exception type is not handled by the review wizard.'))

        corr_before = (
            line.corr_extra_h, line.corr_pto_h, line.corr_annual_d,
        ) if line else None

        if code == 'term_date_mismatch':
            self._apply_termination_decision(line)
            exception._htor_record_review_decision(
                'term_confirmed', reason, status='resolved_other')
            exception.with_context(htor_review_decision=True).mark_resolved()
            line.with_context(htor_skip_run_invalidate=True).action_recalculate_one()
        elif code == 'identity_confirmation':
            self._apply_identity_decision(line)
            decision = (
                'identity_confirmed' if self.identity_decision == 'confirm'
                else 'identity_rejected'
            )
            exception._htor_record_review_decision(
                decision, reason, status='resolved_other')
            exception.with_context(htor_review_decision=True).mark_resolved()
            line.with_context(htor_skip_run_invalidate=True).action_recalculate_one()
        elif code == 'accrual_plan_company_mismatch':
            self._apply_plan_decision(line)
            exception._htor_record_review_decision(
                'plan_selected', reason, status='resolved_other')
            exception.with_context(htor_review_decision=True).mark_resolved()
            line.with_context(htor_skip_run_invalidate=True).action_recalculate_one()
        elif code in BALANCE_REVIEW_CODES:
            if not balance_decision:
                raise UserError(_(
                    'Choose Confirm source / Reject source / Request recalculation.'
                ))
            exception._htor_record_review_decision(balance_decision, reason)
            exception.with_context(htor_review_decision=True).mark_resolved()
            run._htor_invalidate_preview_for_review(
                _('Balance review decision (%(dec)s) on %(emp)s — recalculate and '
                  'approve a new Preview snapshot before Apply.',
                  dec=balance_decision,
                  emp=line.employee_id.display_name if line.employee_id else line.id)
            )
            line.invalidate_recordset(['corr_extra_h', 'corr_pto_h', 'corr_annual_d'])
            after = (line.corr_extra_h, line.corr_pto_h, line.corr_annual_d)
            if after != corr_before:
                raise UserError(_(
                    'Review decision must not silently change correction amounts. '
                    'Recalculate the run explicitly after Preview invalidation.'
                ))
        else:
            raise UserError(_('Unsupported review code: %s') % code)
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
            '%s [%s]' % (
                plan.display_name,
                plan.company_id.display_name if plan.company_id else 'no company',
            ),
        )

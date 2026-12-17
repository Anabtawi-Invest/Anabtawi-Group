# -*- coding: utf-8 -*-
import calendar
from datetime import date

from odoo import api, fields, models, _
from odoo.exceptions import UserError

from .htor_constants import (
    ALLOC_NAME_PREFIX, DAILY_HOURS, EXCLUDED_LEAVE_NAME_SUBSTRINGS,
)
from .htor_engine import MonthInputs, settle_month, net_correction
from .htor_accrual import simulate_accrual_days, resolve_milestone_ref_date


class HtorEmployee(models.Model):
    _name = 'htor.employee'
    _description = 'HTOR Employee Result'
    _order = 'employee_id'

    run_id = fields.Many2one('htor.run', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='run_id.company_id', store=True)
    employee_id = fields.Many2one('hr.employee', required=True, index=True)
    category = fields.Selection([
        ('active', 'Active'),
        ('terminated', 'Terminated'),
        ('transfer', 'Intercompany Transfer'),
        ('unmatched', 'Unmatched'),
        ('exception', 'Exception'),
    ], default='active', required=True)
    hire_date = fields.Date()
    employee_company_id = fields.Many2one(
        'res.company', string='Employee Company',
        related='employee_id.company_id', store=True, readonly=True)
    departure_date_system = fields.Date(
        string='System Departure Date',
        help='Raw departure/fallback date from the employee record (before HTOR override).')
    termination_date = fields.Date(
        string='Termination Date (HTOR)',
        help='Primary: employee.departure_date, then fallbacks; may be overridden.')
    termination_override = fields.Boolean(default=False)
    contract_date_end = fields.Date(string='Contract End (ref)')
    term_date_mismatch = fields.Boolean(
        string='Term Date Mismatch',
        help='True when departure_date and contract_date_end differ.')
    identity_confirmed = fields.Boolean(
        string='Identity Confirmed',
        help='Reviewer confirmed this employee identity is valid for HTOR.')
    identity_rejected = fields.Boolean(
        string='Identity Rejected',
        help='Reviewer rejected this employee identity; Apply stays blocked.')
    allocation_accrual_plan_id = fields.Many2one(
        'hr.leave.accrual.plan', string='Validated Allocation Accrual Plan',
        help='Snapshot of the employee validated accrual allocation plan (if any).')
    allocation_accrual_plan_company_id = fields.Many2one(
        'res.company', string='Allocation Plan Company')
    accrual_plan_override_id = fields.Many2one(
        'hr.leave.accrual.plan', string='Accrual Plan Override',
        help='Reviewer-selected plan for simulation only. Does not modify Odoo allocations.')

    auto_zero_opening = fields.Boolean(
        string='Auto Zero Opening (new hire)',
        help='Hired during recon period and not listed in Excel — openings forced to zero.')
    open_extra_h = fields.Float(digits=(16, 4))
    open_pto_h = fields.Float(digits=(16, 4))
    open_annual_regular_d = fields.Float(digits=(16, 4))

    recon_extra_h = fields.Float(string='Reconstructed Extra (h)', digits=(16, 4))
    recon_pto_h = fields.Float(string='Reconstructed PTO (h)', digits=(16, 4))
    recon_annual_regular_d = fields.Float(digits=(16, 4))
    recon_annual_accrual_d = fields.Float(digits=(16, 4))
    recon_annual_d = fields.Float(
        string='Reconstructed Annual Total (d)', digits=(16, 4),
        compute='_compute_recon_annual', store=True)

    odoo_extra_h = fields.Float(string='Odoo Extra (h)', digits=(16, 4))
    odoo_pto_h = fields.Float(string='Odoo PTO (h)', digits=(16, 4))
    odoo_annual_d = fields.Float(string='Odoo Annual (d)', digits=(16, 4))

    corr_extra_h = fields.Float(string='Correction Extra (h)', digits=(16, 4))
    corr_pto_h = fields.Float(string='Correction PTO (h)', digits=(16, 4))
    corr_annual_d = fields.Float(string='Correction Annual (d)', digits=(16, 4))

    block_apply = fields.Boolean(default=False)
    month_ids = fields.One2many('htor.month', 'employee_line_id', string='Months')
    override_ids = fields.One2many('htor.override', 'employee_line_id', string='Overrides')
    note = fields.Text()

    @api.depends('recon_annual_regular_d', 'recon_annual_accrual_d')
    def _compute_recon_annual(self):
        for rec in self:
            rec.recon_annual_d = (rec.recon_annual_regular_d or 0.0) + (rec.recon_annual_accrual_d or 0.0)

    @api.model
    def _htor_resolve_termination_date(self, employee):
        """departure_date first, then agreed fallbacks."""
        for fname in (
            'departure_date',
            'profile_termination_date',
            'termination_date',
        ):
            if fname in employee._fields and employee[fname]:
                return employee[fname]
        version = getattr(employee, 'version_id', False)
        if version and getattr(version, 'contract_date_end', False):
            return version.contract_date_end
        for fname in ('profile_contract_end_date', 'contract_date_end', 'date_end'):
            if fname in employee._fields and employee[fname]:
                return employee[fname]
        return False

    @api.model
    def _htor_contract_end(self, employee):
        version = getattr(employee, 'version_id', False)
        if version and getattr(version, 'contract_date_end', False):
            return version.contract_date_end
        for fname in ('contract_date_end', 'date_end', 'profile_contract_end_date'):
            if fname in employee._fields and employee[fname]:
                return employee[fname]
        return False

    def _htor_calculate(self):
        for line in self:
            line._htor_calculate_one()

    def _htor_calculate_one(self):
        self.ensure_one()
        run = self.run_id
        emp = self.employee_id
        # Preserve PTO/Annual balance review cases (and their audit) across recalc.
        from .htor_exception import BALANCE_REVIEW_CODES
        self.env['htor.exception'].search([
            ('employee_line_id', '=', self.id),
            ('code', 'not in', list(BALANCE_REVIEW_CODES)),
        ]).unlink()
        self.block_apply = False

        if self.category == 'transfer':
            self.block_apply = True
            self._htor_add_exception(
                'intercompany_transfer', _('Intercompany transfer — manual handling.'), blocking=True)
            return
        if self.category == 'unmatched' or not emp:
            self.block_apply = True
            self._htor_add_exception(
                'unmatched_employee', _('No employee record — cannot apply allocations.'), blocking=True)
            return

        self.departure_date_system = self._htor_resolve_termination_date(emp)
        if not self.termination_override:
            self.termination_date = self.departure_date_system
        self.contract_date_end = self._htor_contract_end(emp)
        self.hire_date = (
            getattr(emp, 'contract_date_start', False)
            or getattr(emp, 'first_contract_date', False)
            or False
        )
        # Compare system departure vs contract end (ignore confirmed override equality)
        self.term_date_mismatch = bool(
            self.departure_date_system and self.contract_date_end
            and self.departure_date_system != self.contract_date_end
        )
        if self.term_date_mismatch and not self.termination_override:
            self._htor_add_exception(
                'term_date_mismatch',
                _('departure_date %(d)s differs from contract_date_end %(c)s. '
                  'Do not guess — confirm the correct last working day via Exception Review.',
                  d=self.departure_date_system, c=self.contract_date_end),
                blocking=False,
                requires_review=True,
            )

        if self.identity_rejected:
            self.block_apply = True
            self._htor_add_exception(
                'identity_rejected',
                _('Employee "%(e)s" (id %(id)s) identity was rejected by reviewer — Apply blocked.',
                  e=emp.name, id=emp.id),
                blocking=True,
            )
        elif (
            (emp.name or '').strip().casefold() == 'accounting manager'
            and not self.identity_confirmed
        ):
            self._htor_add_exception(
                'identity_confirmation',
                _('Employee "%(e)s" (id %(id)s) needs identity confirmation before approval.',
                  e=emp.name, id=emp.id),
                blocking=False,
                requires_review=True,
            )

        self.month_ids.unlink()
        months = self._htor_month_starts(run.date_from, run.date_to)
        e_open = self.open_extra_h or 0.0
        p_open = self.open_pto_h or 0.0
        r_open = self.open_annual_regular_d or 0.0
        a_open = 0.0  # Accrual starts at 0; rebuilt from plan only

        settlement = self.env['pfr.settlement'].sudo()
        # Prefer employee company leave-type config (multi-company runs)
        types = settlement.leave_types(emp.company_id or run.company_id)
        wage = self._htor_wage(emp)
        plan, accrual_alloc = self._htor_resolve_accrual_plan(emp, types)
        ref_date = resolve_milestone_ref_date(
            emp, allocation=accrual_alloc, plan=plan,
            fallback=self.hire_date or run.date_from,
        )
        yearly_accrued = {}  # {year: days} across months for yearly caps

        for m_start, m_end in months:
            # Cap period by hire / termination
            period_from = max(m_start, run.date_from)
            period_to = min(m_end, run.date_to)
            if self.hire_date and period_to < self.hire_date:
                continue
            if self.hire_date and period_from < self.hire_date:
                period_from = self.hire_date
            if self.termination_date and period_from > self.termination_date:
                break
            if self.termination_date and period_to > self.termination_date:
                period_to = self.termination_date

            L = self.env['pfr.day.ledger'].sudo().build(emp, period_from, period_to)
            # Fake slip-like object for overtime_hours
            slip = self.env['hr.payslip'].new({
                'employee_id': emp.id,
                'date_from': period_from,
                'date_to': period_to,
                'company_id': run.company_id.id,
            })
            pre = settlement.preload(slip)
            # Restrict preload balance usage — we do not use old balances as openings
            gross_ot, _rest_taken, ot_parts = settlement.overtime_hours(slip, L, pre)
            ph_ot, reg_ot, rest_ot = ot_parts
            # overtime_hours already returns weighted parts once:
            # Extra earned = raw OT × 1.25; PTO earned = PH/rest × 1.5.
            # Openings are already weighted in Excel — do not re-apply rates here.
            earned_extra = float(reg_ot or 0.0)
            earned_pto = float(ph_ot or 0.0) + float(rest_ot or 0.0)

            # Lateness
            ut_by_day = {}
            for d, a in L.attendances:
                if getattr(a, 'is_public_holiday', False) or d not in L.days or L.days[d] == 'OUT':
                    continue
                ut_by_day[d] = max(ut_by_day.get(d, 0.0), a.daily_undertime_hours or 0.0)
            punch = sum(ut_by_day.values())
            lateness = round(punch + (L.absent_hours or 0.0), 6)

            accrual_d, yearly_accrued = self._htor_simulate_accrual_month(
                emp, plan, accrual_alloc, ref_date, period_from, period_to, yearly_accrued)
            leave_taken_d = self._htor_annual_leave_taken(emp, types, period_from, period_to)
            actual_cash_h = self._htor_actual_undertime_hours(emp, period_from, period_to)

            result = settle_month(MonthInputs(
                open_extra_h=e_open,
                open_pto_h=p_open,
                open_annual_regular_d=r_open,
                open_annual_accrual_d=a_open,
                earned_extra_h=earned_extra,
                earned_pto_h=earned_pto,
                earned_annual_accrual_d=accrual_d,
                lateness_h=lateness,
                annual_leave_taken_d=leave_taken_d,
                actual_cash_deduction_h=actual_cash_h,
                wage=wage,
            ))

            self.env['htor.month'].create({
                'employee_line_id': self.id,
                'run_id': run.id,
                'date_from': period_from,
                'date_to': period_to,
                'open_extra_h': result.open_extra_h,
                'open_pto_h': result.open_pto_h,
                'open_annual_regular_d': result.open_annual_regular_d,
                'open_annual_accrual_d': result.open_annual_accrual_d,
                'earned_extra_h': result.earned_extra_h,
                'earned_pto_h': result.earned_pto_h,
                'earned_annual_accrual_d': result.earned_annual_accrual_d,
                'lateness_h': result.lateness_h,
                'covered_extra_h': result.covered_extra_h,
                'covered_pto_h': result.covered_pto_h,
                'covered_annual_regular_d': result.covered_annual_regular_d,
                'covered_annual_accrual_d': result.covered_annual_accrual_d,
                'leave_annual_regular_d': result.leave_annual_regular_d,
                'leave_annual_accrual_d': result.leave_annual_accrual_d,
                'expected_cash_h': result.expected_cash_h,
                'actual_cash_h': result.actual_cash_h,
                'expected_cash_amount': result.expected_cash_amount,
                'actual_cash_amount': result.actual_cash_amount,
                'comp_extra_h': result.comp_extra_h,
                'comp_pto_h': result.comp_pto_h,
                'comp_annual_regular_d': result.comp_annual_regular_d,
                'comp_annual_accrual_d': result.comp_annual_accrual_d,
                'close_extra_h': result.close_extra_h,
                'close_pto_h': result.close_pto_h,
                'close_annual_regular_d': result.close_annual_regular_d,
                'close_annual_accrual_d': result.close_annual_accrual_d,
            })

            e_open = result.close_extra_h
            p_open = result.close_pto_h
            r_open = result.close_annual_regular_d
            a_open = result.close_annual_accrual_d

        end_date = self.termination_date or run.date_to
        if end_date > run.date_to:
            end_date = run.date_to
        odoo_e, odoo_p, odoo_a = self._htor_odoo_balances(emp, types, end_date)
        self.write({
            'recon_extra_h': e_open,
            'recon_pto_h': p_open,
            'recon_annual_regular_d': r_open,
            'recon_annual_accrual_d': a_open,
            'odoo_extra_h': odoo_e,
            'odoo_pto_h': odoo_p,
            'odoo_annual_d': odoo_a,
            'corr_extra_h': net_correction(e_open, odoo_e),
            'corr_pto_h': net_correction(p_open, odoo_p),
            'corr_annual_d': net_correction(r_open + a_open, odoo_a),
        })

    def _htor_month_starts(self, d_from, d_to):
        months = []
        y, m = d_from.year, d_from.month
        while date(y, m, 1) <= d_to:
            last = calendar.monthrange(y, m)[1]
            months.append((date(y, m, 1), date(y, m, last)))
            if m == 12:
                y, m = y + 1, 1
            else:
                m += 1
        return months

    def _htor_wage(self, emp):
        version = getattr(emp, 'version_id', False)
        return float((version.wage if version and 'wage' in version._fields else 0.0) or emp.wage or 0.0)

    def _htor_resolve_accrual_plan(self, emp, types):
        """Resolve Accrual Plan without cross-company fallbacks.

        Priority:
        0. Reviewer accrual_plan_override_id (simulation only; never writes allocations).
        1. Employee's validated Annual accrual allocation plan (flag if plan.company
           differs from employee.company — still use the allocation plan unless
           overridden).
        2. Accrual plan(s) strictly owned by the employee's company.
        3. If none — blocking exception. Never pick another company's plan or
           "first plan in the database".

        Never creates or writes allocations.
        """
        annual = types.get('annual')
        Alloc = self.env['hr.leave.allocation'].sudo()
        Plan = self.env['hr.leave.accrual.plan'].sudo()
        emp_company = emp.company_id
        accrual_alloc = Alloc.browse()
        plan = Plan.browse()
        self.allocation_accrual_plan_id = False
        self.allocation_accrual_plan_company_id = False

        if annual:
            accrual_alloc = Alloc.search([
                ('employee_id', '=', emp.id),
                ('holiday_status_id', 'in', annual.ids),
                ('allocation_type', '=', 'accrual'),
                ('state', '=', 'validate'),
                ('accrual_plan_id', '!=', False),
            ], order='date_from desc, id desc', limit=1)
            if accrual_alloc:
                self.allocation_accrual_plan_id = accrual_alloc.accrual_plan_id.id
                if 'company_id' in accrual_alloc.accrual_plan_id._fields:
                    self.allocation_accrual_plan_company_id = (
                        accrual_alloc.accrual_plan_id.company_id.id or False)

        # Explicit reviewer override wins for simulation
        if self.accrual_plan_override_id:
            return self.accrual_plan_override_id, accrual_alloc

        if accrual_alloc:
            plan = accrual_alloc.accrual_plan_id
            plan_company = plan.company_id if 'company_id' in plan._fields else Plan.browse()
            if plan_company and emp_company and plan_company != emp_company:
                self._htor_add_exception(
                    'accrual_plan_company_mismatch',
                    _(
                        'Validated accrual allocation plan %(p)s belongs to company %(pc)s '
                        'but employee %(e)s is in %(ec)s. Choose the plan to use in Exception Review.',
                        p=plan.display_name,
                        pc=plan_company.display_name,
                        e=emp.name,
                        ec=emp_company.display_name,
                    ),
                    blocking=False,
                    requires_review=True,
                )

        if not plan:
            if not emp_company:
                self._htor_add_exception(
                    'missing_accrual_plan',
                    _('Employee %(e)s has no company; cannot resolve Accrual Plan.', e=emp.name),
                    blocking=True,
                )
                return plan, accrual_alloc

            if 'company_id' not in Plan._fields:
                self._htor_add_exception(
                    'missing_accrual_plan',
                    _('Accrual Plan model has no company_id; refusing unsafe global fallback for %(e)s.',
                      e=emp.name),
                    blocking=True,
                )
                return plan, accrual_alloc

            company_plans = Plan.search([('company_id', '=', emp_company.id)])
            preferred = company_plans.filtered(
                lambda p: 'annual leave monthly accrual' in (p.name or '').casefold())
            plan = preferred[:1] or company_plans[:1]

            if not plan:
                self._htor_add_exception(
                    'missing_accrual_plan',
                    _('No Accrual Plan configured for employee company %(c)s (%(e)s).',
                      c=emp_company.display_name, e=emp.name),
                    blocking=True,
                )
            else:
                self._htor_add_exception(
                    'missing_accrual_allocation',
                    _(
                        'No validated Annual accrual allocation for %(e)s; '
                        'using employee-company plan %(p)s for simulation only.',
                        e=emp.name, p=plan.display_name,
                    ),
                    blocking=False,
                )
        return plan, accrual_alloc

    def _htor_simulate_accrual_month(self, emp, plan, accrual_alloc, ref_date, period_from, period_to, yearly_accrued):
        """Simulate Accrual days for one month. Does not write allocations.

        Credit window (historical reconstruction):
        - Start: max(period_from, hire_date). Odoo accrual allocation date_from is
          NOT used — Excel Regular covers pre-recon openings; accrual rebuilds from
          recon start (or hire if hired during the run).
        - End: min(period_to, termination_date, allocation date_to).
        - Plan level start still applied inside simulate_accrual_days.
        """
        if not plan:
            return 0.0, yearly_accrued

        # Hired before recon: period_from is already run.date_from (caller).
        # Hired during period: caller already raised period_from to hire_date;
        # max with hire_date keeps that safe if hire_date is set on the line.
        credit_from = max(period_from, self.hire_date or period_from)
        # Do not credit after allocation closed at termination
        credit_to = period_to
        if accrual_alloc and accrual_alloc.date_to:
            credit_to = min(credit_to, accrual_alloc.date_to)
        if self.termination_date:
            credit_to = min(credit_to, self.termination_date)

        if not ref_date:
            ref_date = self.hire_date or credit_from

        sim = simulate_accrual_days(
            plan, ref_date, credit_from, credit_to, yearly_already=yearly_accrued)
        if sim.error == 'no_levels':
            self._htor_add_exception(
                'invalid_accrual_plan',
                _('Accrual Plan %(p)s has no levels.', p=plan.display_name),
                blocking=True,
            )
            return 0.0, yearly_accrued
        if sim.error and sim.error not in ('invalid_window',):
            self._htor_add_exception(
                'accrual_sim_error',
                _('Accrual simulation error for %(e)s: %(err)s', e=emp.name, err=sim.error),
                blocking=False,
            )
        return sim.days, dict(sim.yearly_after or yearly_accrued or {})

    def _htor_annual_leave_taken(self, emp, types, period_from, period_to):
        annual = types.get('annual')
        if not annual or 'hr.leave' not in self.env:
            return 0.0
        Leave = self.env['hr.leave'].sudo()
        leaves = Leave.search([
            ('employee_id', '=', emp.id),
            ('holiday_status_id', 'in', annual.ids),
            ('state', '=', 'validate'),
            ('request_date_from', '<=', period_to),
            ('request_date_to', '>=', period_from),
        ])
        days = 0.0
        for leave in leaves:
            name = leave.name or ''
            if any(s in name for s in EXCLUDED_LEAVE_NAME_SUBSTRINGS):
                continue
            l_from = leave.request_date_from or fields.Date.to_date(leave.date_from)
            l_to = leave.request_date_to or fields.Date.to_date(leave.date_to)
            # Allocate by overlapping calendar days / total leave days
            total_days = max(1, (l_to - l_from).days + 1)
            overlap_from = max(l_from, period_from)
            overlap_to = min(l_to, period_to)
            if overlap_from > overlap_to:
                continue
            overlap_days = (overlap_to - overlap_from).days + 1
            leave_days = leave.number_of_days or float(total_days)
            days += leave_days * (overlap_days / float(total_days))
        return round(days, 6)

    def _htor_actual_undertime_hours(self, emp, period_from, period_to):
        """Read-only: convert DED_UNDERTIME amount back to hours when possible."""
        Slip = self.env['hr.payslip'].sudo()
        slips = Slip.search([
            ('employee_id', '=', emp.id),
            ('state', 'in', ('done', 'paid', 'verify', 'draft')),
            ('date_from', '<=', period_to),
            ('date_to', '>=', period_from),
        ])
        # Prefer confirmed
        done = slips.filtered(lambda s: s.state in ('done', 'paid'))
        slips = done or slips
        hours = 0.0
        wage = self._htor_wage(emp)
        for slip in slips:
            for line in slip.line_ids:
                if line.code != 'DED_UNDERTIME':
                    continue
                # Prefer stored undertime field when slip period matches
                if 'undertime_cash_deduction_hours' in slip._fields and slip.undertime_cash_deduction_hours:
                    hours += float(slip.undertime_cash_deduction_hours)
                elif wage:
                    hours += float(line.total or 0.0) * 240.0 / wage
                else:
                    hours += float(line.total or 0.0)
        return round(hours, 6)

    def _htor_odoo_balances(self, emp, types, end_date):
        """Full Time Off remaining (do not strip corrective allocations)."""
        settlement = self.env['pfr.settlement'].sudo()
        type_ids = list((types['extra'] | types['pto'] | types['annual']).ids)
        # Newer payroll_fix_recon accepts target_date; older builds do not.
        try:
            bal = settlement.balance_hours([emp.id], type_ids, target_date=end_date)
        except TypeError:
            bal = settlement.balance_hours([emp.id], type_ids)
        e = sum(bal.get((emp.id, t), 0.0) for t in types['extra'].ids)
        p = sum(bal.get((emp.id, t), 0.0) for t in types['pto'].ids)
        a_h = sum(bal.get((emp.id, t), 0.0) for t in types['annual'].ids)
        return round(e, 4), round(p, 4), round(a_h / DAILY_HOURS, 4)

    def _htor_add_exception(self, code, message, blocking=False, requires_review=False):
        from .htor_exception import REVIEW_CODES
        requires_review = bool(requires_review or code in REVIEW_CODES)
        self.env['htor.exception'].create({
            'run_id': self.run_id.id,
            'employee_line_id': self.id,
            'code': code,
            'name': message,
            'blocking': blocking,
            'requires_review': requires_review,
            'resolved': False,
        })
        if blocking:
            self.block_apply = True

    def action_recalculate_one(self):
        """Recalculate this employee only. Never writes payslips or allocations."""
        self.ensure_one()
        if self.run_id.state in ('approved', 'applied'):
            raise UserError(_(
                'Cannot recalculate employees on an approved/applied run. '
                'Reset or rollback first, then Preview and approve again.'
            ))
        self._htor_calculate_one()
        return True

    def _htor_apply_corrections(self, preview_snapshot=None):
        """Apply frozen Preview corrections. Never recompute deltas from live Odoo."""
        if not preview_snapshot:
            raise UserError(_(
                'Apply requires an approved Preview snapshot. '
                'Corrections are never taken from live balances.'
            ))
        snap_lines = {
            sl.employee_line_id.id: sl
            for sl in preview_snapshot.line_ids
        }
        for line in self:
            if line.block_apply:
                continue
            if line.category in ('transfer', 'unmatched'):
                continue
            frozen = snap_lines.get(line.id)
            if not frozen:
                # Employee was excluded from approval pack (blocked/unmatched)
                continue
            line._htor_apply_one(frozen_snapshot_line=frozen)

    def _htor_apply_one(self, frozen_snapshot_line=None):
        self.ensure_one()
        if not frozen_snapshot_line:
            raise UserError(_(
                'Apply for %s requires a frozen Preview snapshot line. '
                'Live correction amounts are never used.'
            ) % (self.employee_id.display_name if self.employee_id else self.id))
        run = self.run_id
        existing = run.allocation_ids.filtered(
            lambda a: a.employee_line_id == self and a.state == 'applied')
        if existing:
            raise UserError(_('Corrections already applied for %s.') % self.employee_id.name)

        # Frozen pack only — never silent live recalc of corr_*
        corr_extra = frozen_snapshot_line.corr_extra_h
        corr_pto = frozen_snapshot_line.corr_pto_h
        corr_annual = frozen_snapshot_line.corr_annual_d
        recon_extra = frozen_snapshot_line.recon_extra_h
        recon_pto = frozen_snapshot_line.recon_pto_h
        recon_annual = frozen_snapshot_line.recon_annual_d
        odoo_extra = frozen_snapshot_line.odoo_extra_h
        odoo_pto = frozen_snapshot_line.odoo_pto_h
        odoo_annual = frozen_snapshot_line.odoo_annual_d
        calc_ver = frozen_snapshot_line.snapshot_id.calculation_version

        settlement = self.env['pfr.settlement'].sudo()
        types = settlement.leave_types(self.employee_id.company_id or run.company_id)
        end_date = self.termination_date or run.date_to
        # Extra/PTO already weighted hours → convert to allocation days via /8 only.
        # Annual already days. Never ×1.25 / ×1.5 here.
        payloads = [
            ('extra', types['extra'][:1], corr_extra, True, recon_extra, odoo_extra),
            ('pto', types['pto'][:1], corr_pto, True, recon_pto, odoo_pto),
            ('annual', types['annual'][:1], corr_annual, False, recon_annual, odoo_annual),
        ]
        Alloc = self.env['hr.leave.allocation'].sudo()
        for kind, leave_type, corr, is_hours, reconstructed, odoo_actual in payloads:
            if not leave_type or abs(corr or 0.0) < 0.0001:
                continue
            days = (corr / DAILY_HOURS) if is_hours else corr
            name = '%s %s %s' % (ALLOC_NAME_PREFIX, run.name, kind)
            vals = {
                'name': name,
                'employee_id': self.employee_id.id,
                'holiday_status_id': leave_type.id,
                'number_of_days': round(days, 4),
                'date_from': end_date,
                'allocation_type': 'regular',
            }
            if 'holiday_type' in Alloc._fields:
                vals['holiday_type'] = 'employee'
            alloc = Alloc.with_context(
                mail_create_nolog=True,
                mail_notrack=True,
                tracking_disable=True,
                leave_fast_create=True,
                mail_activity_automation_skip=True,
                pfr_allow_terminated_leave=True,
            ).create(vals)
            if alloc.state != 'validate':
                try:
                    alloc.action_approve()
                    alloc.invalidate_recordset()
                    if alloc.state == 'validate1':
                        alloc._action_validate()
                except Exception:
                    pass
            if alloc.state != 'validate':
                alloc.write({'state': 'validate'})
            self.env['htor.allocation'].create({
                'run_id': run.id,
                'employee_line_id': self.id,
                'leave_type_id': leave_type.id,
                'allocation_id': alloc.id,
                'kind': kind,
                'correction_days': round(days, 4),
                'reconstructed': reconstructed,
                'odoo_actual': odoo_actual,
                'calculation_version': calc_ver,
                'state': 'applied',
                'effective_date': end_date,
            })

# -*- coding: utf-8 -*-
"""Aug→Nov payslip cash replay + Extra/PTO bank corrections.

Annual Leave employee Diff formula stays in leave_balance_recon.py (unchanged).
This file only adds monthly settlement replay and Extra/PTO/cash fix actions.
"""
import math
from collections import defaultdict
from datetime import date

from dateutil.relativedelta import relativedelta

from odoo import api, fields, models, _
from odoo.exceptions import UserError

from .leave_balance_recon import ALLOC_CTX, DAILY_HOURS, ZERO_EPS, _logger

try:
    from odoo.addons.payroll_fix_recon.models import pfr_utils as U
    OT_RATE = U.OT_RATE
    PH_RATE = U.PH_RATE
    HOURLY_DIVISOR = U.HOURLY_DIVISOR
except Exception:  # pragma: no cover
    OT_RATE = 1.25
    PH_RATE = 1.5
    HOURLY_DIVISOR = 240.0


class LeaveBalanceReconRunMonth(models.Model):
    _inherit = 'leave.balance.recon.run'

    period_start = fields.Date(
        string='Replay From',
        required=True,
        default=lambda self: date(2026, 8, 1),
        help='First month included in cash/bank replay (default Aug 2026).',
    )
    period_end = fields.Date(
        string='Replay To',
        required=True,
        default=lambda self: date(2026, 11, 30),
        help='Last month included in cash/bank replay (default Nov 2026).',
    )
    extra_leave_type_id = fields.Many2one(
        'hr.leave.type', string='Extra Hours Type',
        default=lambda self: self._default_extra_type(),
    )
    pto_leave_type_id = fields.Many2one(
        'hr.leave.type', string='Paid Time Off Type',
        default=lambda self: self._default_pto_type(),
    )
    cash_input_type_id = fields.Many2one(
        'hr.payslip.input.type', string='Cash Correction Other Input',
        help='Other Input type used on the next draft payslip to refund/deduct cash lateness Diff.',
        default=lambda self: self._default_cash_input_type(),
    )
    month_line_ids = fields.One2many('leave.balance.recon.month', 'run_id', string='Month Lines')
    cash_over_count = fields.Integer(compute='_compute_cash_counts')
    cash_under_count = fields.Integer(compute='_compute_cash_counts')

    @api.model
    def _default_extra_type(self):
        return self.env['hr.leave.type'].sudo().search([
            '|', ('name', 'ilike', 'Extra Hours'), ('name', 'ilike', 'إضافي'),
        ], limit=1)

    @api.model
    def _default_pto_type(self):
        return self.env['hr.leave.type'].sudo().search([
            '|', ('name', 'ilike', 'Paid Time Off'), ('name', 'ilike', 'مدفوع'),
        ], limit=1)

    @api.model
    def _default_cash_input_type(self):
        InputType = self.env['hr.payslip.input.type'].sudo()
        found = InputType.search([('code', '=', 'LBR_CASH_ADJ')], limit=1)
        if found:
            return found
        try:
            return InputType.create({
                'code': 'LBR_CASH_ADJ',
                'name': 'Leave Balance Cash Correction',
            })
        except Exception:
            return InputType.search([], limit=1)

    @api.depends('month_line_ids.cash_diff_hours')
    def _compute_cash_counts(self):
        for run in self:
            run.cash_over_count = len(run.month_line_ids.filtered(lambda m: m.cash_diff_hours > 0.01))
            run.cash_under_count = len(run.month_line_ids.filtered(lambda m: m.cash_diff_hours < -0.01))

    def _iter_months(self, until_date=None):
        self.ensure_one()
        cur = date(self.period_start.year, self.period_start.month, 1)
        end = date(self.period_end.year, self.period_end.month, 1)
        if until_date:
            until_month = date(until_date.year, until_date.month, 1)
            if until_month < end:
                end = until_month
        while cur <= end:
            nxt = cur + relativedelta(months=1)
            yield cur, nxt - relativedelta(days=1)
            cur = nxt

    def _missing_25_aug_holiday_hours(self, employee, slip, already_weighted_hours):
        """Real hours worked on 25 August that the unreconciled slip did not credit.

        Every employee who worked on 25 August 2026 is treated as approved.
        Hours already present in the settlement holiday total are not added again.
        """
        self.ensure_one()
        holiday = date(2026, 8, 25)
        if not employee or not slip or not slip.date_from or not slip.date_to:
            return 0.0
        if not (slip.date_from <= holiday <= slip.date_to):
            return 0.0
        if 'hr.attendance' not in self.env:
            return 0.0
        attendances = self.env['hr.attendance'].sudo().search([
            ('employee_id', '=', employee.id),
            ('check_in', '>=', '%s 00:00:00' % holiday),
            ('check_in', '<', '2026-08-26 00:00:00'),
        ])
        worked = sum(
            float(getattr(att, 'net_worked_hours', 0.0) or att.worked_hours or 0.0)
            for att in attendances
        )
        if worked < 0.01:
            return 0.0
        already_real = float(already_weighted_hours or 0.0) / PH_RATE
        return round(max(0.0, worked - already_real), 2)

    def _false_leave_absence(self, employee, slip):
        """Absent hours counted on days that already have an approved paid leave.

        The day ledger buckets a day as ABSENT from the Absent work entry and does
        not let the approved leave override that bucket. Those hours must not be
        settled again. Returns (hours, dates).
        """
        self.ensure_one()
        if not employee or not slip or not slip.date_from or not slip.date_to:
            return 0.0, []
        if 'pfr.day.ledger' not in self.env or 'hr.work.entry' not in self.env:
            return 0.0, []
        Ledger = self.env['pfr.day.ledger'].sudo()
        ledger = Ledger.build(employee, slip.date_from, slip.date_to)
        dates = [
            d for d, bucket in (ledger.days or {}).items()
            if bucket == 'ABSENT' and d in ledger.paid_leave_dates
        ]
        if not dates:
            return 0.0, []
        date_set = set(dates)
        hours_by_date = defaultdict(float)
        WorkEntry = self.env['hr.work.entry'].sudo()
        entries = WorkEntry.search([
            ('employee_id', '=', employee.id),
            ('state', '!=', 'cancelled'),
        ] + U.we_date_domain(WorkEntry, slip.date_from, slip.date_to))
        for entry in entries:
            day = U.we_date(entry)
            wet = entry.work_entry_type_id
            if day in date_set and wet and Ledger.classify_type(wet) == 'ABSENT':
                hours_by_date[day] += entry.duration or 0.0
        total = 0.0
        for day in dates:
            total += hours_by_date.get(day) or DAILY_HOURS
        return round(total, 2), sorted(dates)

    def _annual_settlement_hours(self, employee, month_start, month_end):
        """Annual Leave hours already consumed by Lateness Settlement leaves in the month."""
        self.ensure_one()
        if not employee or not self.leave_type_id:
            return 0.0
        leaves = self.env['hr.leave'].sudo().search([
            ('employee_id', '=', employee.id),
            ('holiday_status_id', '=', self.leave_type_id.id),
            ('state', '=', 'validate'),
            ('request_date_from', '>=', month_start),
            ('request_date_from', '<=', month_end),
            ('name', 'ilike', 'Lateness Settlement'),
        ])
        return round(sum(float(leave.number_of_days or 0.0) for leave in leaves) * DAILY_HOURS, 2)

    def _slip_wage(self, slip, employee):
        wage = 0.0
        if slip and hasattr(slip, '_pfr_wage'):
            try:
                wage = float(slip._pfr_wage() or 0.0)
            except Exception:
                wage = 0.0
        if not wage and employee:
            version = getattr(employee, 'version_id', False)
            wage = float((version.wage if version else 0.0) or employee.wage or 0.0)
        return wage

    def _replay_employee_months(self, employee, excel_annual_days, excel_extra_hours, excel_pto_hours, until_date=None):
        """Replay PFR steps 1–4 month by month from Excel openings.

        until_date: stop accrual/replay on/after this day (termination).
        Returns (month_vals_list, final_extra_real, final_pto_real).
        Annual running bank is used only for settlement cash; Annual Diff on the
        employee line remains Excel+Accrued-Taken vs Current (capped at until_date).
        """
        self.ensure_one()
        Payslip = self.env['hr.payslip'].sudo()
        # Excel Extra Hours is already weighted (x1.25); convert to real hours for the replay bank.
        extra_real = float(excel_extra_hours or 0.0) / OT_RATE
        pto_real = float(excel_pto_hours or 0.0)
        annual_hours = float(excel_annual_days or 0.0) * DAILY_HOURS
        month_vals = []
        until_date = until_date or self.period_end

        allow_pto = bool(getattr(employee, 'allow_pto_lateness_deduction', True))
        allow_annual = bool(getattr(employee, 'allow_annual_leave_lateness_deduction', True))
        bank_types = self.env['pfr.settlement'].sudo().leave_types(self.company_id)
        extra_type_ids = bank_types['extra'].ids if bank_types.get('extra') else []
        pto_type_ids = bank_types['pto'].ids if bank_types.get('pto') else []

        for month_start, month_end in self._iter_months(until_date=until_date):
            effective_end = month_end if month_end <= until_date else until_date
            if effective_end < month_start:
                continue
            missing_hol_h = 0.0

            slip = Payslip.search([
                ('employee_id', '=', employee.id),
                ('date_to', '>=', month_start),
                ('date_to', '<=', month_end),
                ('state', 'not in', ('cancel',)),
            ], order='id desc', limit=1)

            if not slip:
                month_vals.append({
                    'month_date': month_start,
                    'payslip_id': False,
                    'note': _('No payslip'),
                })
                continue

            if slip.state in ('draft', 'verify'):
                gross_ut = round(
                    float(slip.lateness_covered_by_extra_hours or 0.0)
                    + float(slip.lateness_covered_by_pto or 0.0)
                    + float(slip.lateness_covered_by_annual_leave or 0.0)
                    + float(slip.undertime_cash_deduction_hours or 0.0),
                    2,
                )
                month_vals.append({
                    'month_date': month_start,
                    'payslip_id': slip.id,
                    'gross_undertime': gross_ut,
                    'note': _('Draft slip #%s — not yet confirmed; lateness will be deducted on slip compute.') % slip.id,
                })
                continue

            # Accrue annual only through termination / month end (for cash bank).
            accrued_m = self._compute_accrued_days(employee, month_start, effective_end)
            annual_hours += accrued_m * DAILY_HOURS
            # Manual annual leaves this month (exclude lateness settlements — those are step 3).
            leaves = self.env['hr.leave'].sudo().search([
                ('employee_id', '=', employee.id),
                ('holiday_status_id', '=', self.leave_type_id.id),
                ('state', '=', 'validate'),
                ('request_date_from', '>=', month_start),
                ('request_date_from', '<=', effective_end),
            ])
            manual_taken_days = sum(
                float(l.number_of_days or 0.0)
                for l in leaves
                if 'Lateness Settlement' not in (l.name or '')
            )
            annual_hours = max(0.0, annual_hours - manual_taken_days * DAILY_HOURS)

            if extra_type_ids:
                extra_leaves = self.env['hr.leave'].sudo().search([
                    ('employee_id', '=', employee.id),
                    ('holiday_status_id', 'in', extra_type_ids),
                    ('state', '=', 'validate'),
                    ('request_date_from', '>=', month_start),
                    ('request_date_from', '<=', effective_end),
                ])
                manual_extra_h = sum(
                    float(l.number_of_hours or (l.number_of_days or 0.0) * DAILY_HOURS)
                    for l in extra_leaves
                    if 'Lateness Settlement' not in (l.name or '')
                )
                extra_real = max(0.0, extra_real - manual_extra_h)

            if pto_type_ids:
                pto_leaves = self.env['hr.leave'].sudo().search([
                    ('employee_id', '=', employee.id),
                    ('holiday_status_id', 'in', pto_type_ids),
                    ('state', '=', 'validate'),
                    ('request_date_from', '>=', month_start),
                    ('request_date_from', '<=', effective_end),
                ])
                manual_pto_h = sum(
                    float(l.number_of_hours or (l.number_of_days or 0.0) * DAILY_HOURS)
                    for l in pto_leaves
                    if 'Lateness Settlement' not in (l.name or '')
                )
                pto_real = max(0.0, pto_real - manual_pto_h / PH_RATE)

            gross_ut = float(slip.attendance_gross_undertime or 0.0)
            reg_ot = float(getattr(slip, 'overtime_regular_hours', 0.0) or 0.0)
            ph_ot = float(getattr(slip, 'overtime_holiday_hours', 0.0) or 0.0)
            rest_ot = float(getattr(slip, 'overtime_rest_hours', 0.0) or 0.0)
            pto_earned = float(getattr(slip, 'overtime_pto_hours', 0.0) or (ph_ot + rest_ot))
            # A paid slip that was never reconciled keeps these fields at 0.
            # The audit calculation must still use attendance and absence.
            if 'is_reconciled' in slip._fields and not slip.is_reconciled:
                ledger = self.env['pfr.day.ledger'].sudo().build(
                    employee, slip.date_from, slip.date_to)
                sett = self.env['pfr.settlement'].sudo()
                computed = sett.compute(slip, ledger, sett.preload(slip))
                gross_ut = float(computed.get('attendance_gross_undertime') or 0.0)
                reg_ot = float(computed.get('overtime_regular_hours') or 0.0)
                ph_ot = float(computed.get('overtime_holiday_hours') or 0.0)
                rest_ot = float(computed.get('overtime_rest_hours') or 0.0)
                pto_earned = float(computed.get('overtime_pto_hours') or (ph_ot + rest_ot))
                # 25 August holiday work is approved for every employee who worked
                # that day. A paid slip that was never reconciled can still store
                # holiday hours at 0 when the attendance approved-hours field is 0.
                missing_hol_h = self._missing_25_aug_holiday_hours(employee, slip, ph_ot)
                if missing_hol_h > 0.01:
                    ph_ot = round(ph_ot + missing_hol_h * PH_RATE, 2)
                    pto_earned = round(pto_earned + missing_hol_h * PH_RATE, 2)

            # Approved leave days that still carry an Absent work entry were added
            # to the payslip lateness. Replay the month without those hours.
            false_absence_h, false_dates = self._false_leave_absence(employee, slip)
            gross_before_leave = gross_ut
            if false_absence_h > 0.01:
                gross_ut = round(max(0.0, gross_ut - false_absence_h), 2)

            total_extra = round(extra_real * OT_RATE + reg_ot, 2)
            covered_extra = round(min(gross_ut, total_extra), 2)
            remaining = round(gross_ut - covered_extra, 2)
            extra_real = round(max(0.0, total_extra - covered_extra) / OT_RATE, 2)

            total_pto = round(pto_real * PH_RATE + pto_earned, 2)
            covered_pto = 0.0
            if remaining > 0.01 and total_pto > 0.01 and allow_pto:
                covered_pto = round(min(remaining, math.floor(total_pto * 100) / 100.0), 2)
                remaining = round(remaining - covered_pto, 2)
            pto_real = round(max(0.0, total_pto - covered_pto) / PH_RATE, 2)

            covered_annual = 0.0
            if remaining > 0.01 and allow_annual and annual_hours > 0.01:
                covered_annual = min(remaining, math.floor(annual_hours * 100) / 100.0)
                remaining = round(remaining - covered_annual, 2)
                annual_hours = max(0.0, annual_hours - covered_annual)

            should_cash = remaining if remaining >= 0.01 else 0.0
            actual_cash = float(slip.undertime_cash_deduction_hours or 0.0)
            # Settlement leaves already reduced the Annual Leave balance. Refund
            # only the hours those leaves took above the corrected coverage.
            actual_annual_h = self._annual_settlement_hours(employee, month_start, effective_end)
            annual_refund_h = round(max(0.0, actual_annual_h - covered_annual), 2)
            cash_diff_h = round(actual_cash - should_cash, 2)
            wage = self._slip_wage(slip, employee)
            cash_diff_amt = round(cash_diff_h * wage / HOURLY_DIVISOR, 3) if wage else 0.0

            month_vals.append({
                'month_date': month_start,
                'payslip_id': slip.id,
                'gross_undertime': gross_ut,
                'false_absence_hours': false_absence_h,
                'gross_undertime_before_leave': gross_before_leave,
                'annual_refund_hours': annual_refund_h,
                'actual_covered_extra': float(slip.lateness_covered_by_extra_hours or 0.0),
                'should_covered_extra': covered_extra,
                'actual_covered_pto': float(slip.lateness_covered_by_pto or 0.0),
                'should_covered_pto': covered_pto,
                'actual_covered_annual': float(slip.lateness_covered_by_annual_leave or 0.0),
                'should_covered_annual': covered_annual,
                'actual_cash_hours': actual_cash,
                'should_cash_hours': should_cash,
                'cash_diff_hours': cash_diff_h,
                'cash_diff_amount': cash_diff_amt,
                'wage': wage,
                'note': _(
                    'Actual cash %(a).2fh - Should cash %(s).2fh = Diff %(d).2fh (%(amt).3f)'
                    '%(leave)s'
                ) % {
                    'a': actual_cash, 's': should_cash, 'd': cash_diff_h, 'amt': cash_diff_amt,
                    'leave': (
                        _(' | Approved leave counted as absence: %.2fh removed from lateness; Annual settlement refund %.2fh')
                        % (false_absence_h, annual_refund_h)
                        if false_absence_h > 0.01 or annual_refund_h > 0.01 else ''
                    ) + (
                        _(' | 25 August holiday work %.2fh credited as Paid Time Off')
                        % missing_hol_h
                        if missing_hol_h > 0.01 else ''
                    ),
                },
            })

        return month_vals, extra_real, pto_real

    def action_create_all_bank_allocations(self):
        """Create Annual + Extra + PTO correction allocations for all pending diffs."""
        self.ensure_one()
        self.action_create_all_allocations()  # annual (existing)
        for line in self.line_ids.filtered('employee_id'):
            line._create_extra_allocation()
            line._create_pto_allocation()
        return self._action_open_form()

    def action_create_all_cash_inputs(self):
        """Push net cash correction Other Input onto each employee's next draft payslip."""
        self.ensure_one()
        if not self.cash_input_type_id:
            raise UserError(_("Set Cash Correction Other Input on the run first."))
        done = 0
        for line in self.line_ids.filtered(lambda l: l.employee_id and abs(l.cash_diff_amount_total) >= 0.01):
            if line._create_cash_other_input():
                done += 1
        if not done:
            raise UserError(_("No cash corrections to post (or no draft next payslip found)."))
        return self._action_open_form()


class LeaveBalanceReconLineMonth(models.Model):
    _inherit = 'leave.balance.recon.line'

    excel_extra_hours = fields.Float(
        string='Excel Extra Days', digits=(16, 4),
        help='Opening Extra Hours from Excel, in days (×8 → hours in settlement replay).',
    )
    excel_pto_hours = fields.Float(
        string='Excel PTO Days', digits=(16, 4),
        help='Opening PTO from Excel, in days (×8 → hours in settlement replay).',
    )
    should_extra_hours = fields.Float(
        string='Should Extra Hours', digits=(16, 4),
        help='Excel Extra opening only (days×8). Replay earnings are not included in bank Diff.',
    )
    current_extra_hours = fields.Float(string='Current Extra Hours', digits=(16, 4))
    diff_extra_hours = fields.Float(
        string='Diff Extra Hours', digits=(16, 4),
        help='Excel opening hours − Odoo Current. Not affected by monthly OT earned in replay.',
    )
    should_pto_hours = fields.Float(
        string='Should PTO Hours', digits=(16, 4),
        help='Ending PTO balance in real hours after Aug→Nov replay.',
    )
    current_pto_hours = fields.Float(string='Current PTO Hours', digits=(16, 4))
    diff_pto_hours = fields.Float(
        string='Diff PTO Hours', digits=(16, 4),
        help='Should PTO Hours − Current PTO Hours (real hours).',
    )
    cash_diff_hours_total = fields.Float(string='Cash Diff Hours (Aug–Nov)', digits=(16, 2))
    cash_diff_amount_total = fields.Float(string='Cash Diff Amount (Aug–Nov)', digits=(16, 3))
    extra_allocation_id = fields.Many2one('hr.leave.allocation', string='Extra Correction', copy=False)
    pto_allocation_id = fields.Many2one('hr.leave.allocation', string='PTO Correction', copy=False)
    cash_input_payslip_id = fields.Many2one('hr.payslip', string='Cash Input Payslip', copy=False)
    month_line_ids = fields.One2many('leave.balance.recon.month', 'line_id', string='Months')

    def _create_extra_allocation(self):
        self.ensure_one()
        if self.extra_allocation_id or not self.employee_id:
            return self.extra_allocation_id
        # Diff hours → days (8h = 1 day), same as PFR
        days = round((self.diff_extra_hours or 0.0) / DAILY_HOURS, 4)
        if abs(days) < ZERO_EPS:
            return False
        leave_type = self.run_id.extra_leave_type_id
        if not leave_type:
            return False
        return self._create_typed_allocation(leave_type, days, 'extra_allocation_id', _('Extra'))

    def _create_pto_allocation(self):
        self.ensure_one()
        if self.pto_allocation_id or not self.employee_id:
            return self.pto_allocation_id
        # Diff PTO hours are in real hours; allocations store real days (÷8).
        days = round((self.diff_pto_hours or 0.0) / DAILY_HOURS, 4)
        if abs(days) < ZERO_EPS:
            return False
        leave_type = self.run_id.pto_leave_type_id
        if not leave_type:
            return False
        return self._create_typed_allocation(leave_type, days, 'pto_allocation_id', _('PTO'))

    def _create_typed_allocation(self, leave_type, days, field_name, label):
        Alloc = self.env['hr.leave.allocation'].sudo()
        name = _('Leave Balance Recon %s %s (diff %s d)') % (
            label, fields.Date.to_string(self.run_id.as_of_date), days,
        )
        vals = {
            'name': name,
            'employee_id': self.employee_id.id,
            'holiday_status_id': leave_type.id,
            'number_of_days': days,
            'date_from': self.run_id.as_of_date,
        }
        if 'holiday_type' in Alloc._fields:
            vals['holiday_type'] = 'employee'
        if 'allocation_type' in Alloc._fields:
            vals['allocation_type'] = 'regular'
        alloc = Alloc.with_context(**ALLOC_CTX).create(vals)
        self._validate_allocation(alloc)
        self[field_name] = alloc.id
        return alloc

    def _create_cash_other_input(self):
        """Post correction = -cash_diff_amount on next draft/verify payslip after period_end."""
        self.ensure_one()
        if self.cash_input_payslip_id or not self.employee_id:
            return self.cash_input_payslip_id
        amount = round(-(self.cash_diff_amount_total or 0.0), 3)  # reverse the error
        if abs(amount) < 0.01:
            return False
        run = self.run_id
        Payslip = self.env['hr.payslip'].sudo()
        slip = Payslip.search([
            ('employee_id', '=', self.employee_id.id),
            ('date_from', '>', run.period_end),
            ('state', 'in', ('draft', 'verify')),
        ], order='date_from asc', limit=1)
        if not slip:
            return False
        itype = run.cash_input_type_id
        Input = self.env['hr.payslip.input'].sudo()
        vals = {'amount': amount, 'input_type_id': itype.id}
        if 'name' in Input._fields:
            vals['name'] = _('Leave balance cash correction Aug–Nov')
        if 'quantity' in Input._fields:
            vals['quantity'] = abs(self.cash_diff_hours_total or 0.0)
        existing = slip.input_line_ids.filtered(lambda l: l.input_type_id == itype)[:1]
        if existing:
            existing.write({'amount': amount, **({'quantity': vals['quantity']} if 'quantity' in Input._fields else {})})
        else:
            slip.write({'input_line_ids': [(0, 0, vals)]})
        self.cash_input_payslip_id = slip.id
        return slip

    def action_create_extra_allocation(self):
        for line in self:
            line._create_extra_allocation()
        return True

    def action_create_pto_allocation(self):
        for line in self:
            line._create_pto_allocation()
        return True

    def action_create_cash_input(self):
        missing = []
        for line in self:
            if abs(line.cash_diff_amount_total or 0.0) < 0.01:
                continue
            if not line._create_cash_other_input():
                missing.append(line.employee_id.name or line.excel_name)
        if missing:
            raise UserError(_(
                "No draft payslip after %s for: %s"
            ) % (self[:1].run_id.period_end, ', '.join(missing[:10])))
        return True


class LeaveBalanceReconMonth(models.Model):
    _name = 'leave.balance.recon.month'
    _description = 'Leave Balance Recon Month Diff'
    _order = 'month_date asc, id'

    run_id = fields.Many2one('leave.balance.recon.run', required=True, ondelete='cascade')
    line_id = fields.Many2one('leave.balance.recon.line', required=True, ondelete='cascade')
    employee_id = fields.Many2one(related='line_id.employee_id', store=True)
    month_date = fields.Date(string='Month', required=True)
    payslip_id = fields.Many2one('hr.payslip', string='Payslip')
    gross_undertime = fields.Float(digits=(16, 2))
    gross_undertime_before_leave = fields.Float(
        string='Lateness Before Leave Correction', digits=(16, 2),
        help='Payslip lateness before removing Absent hours on approved leave days.',
    )
    false_absence_hours = fields.Float(
        string='Leave Days Counted As Absence', digits=(16, 2),
        help='Absent hours on days already covered by an approved paid leave.',
    )
    annual_refund_hours = fields.Float(
        string='Annual Settlement Refund', digits=(16, 2),
        help='Annual Lateness Settlement hours above the corrected Annual coverage.',
    )
    actual_covered_extra = fields.Float(digits=(16, 2))
    should_covered_extra = fields.Float(digits=(16, 2))
    actual_covered_pto = fields.Float(digits=(16, 2))
    should_covered_pto = fields.Float(digits=(16, 2))
    actual_covered_annual = fields.Float(digits=(16, 2))
    should_covered_annual = fields.Float(digits=(16, 2))
    actual_cash_hours = fields.Float(string='Actual Cash Hours', digits=(16, 2))
    should_cash_hours = fields.Float(string='Should Cash Hours', digits=(16, 2))
    cash_diff_hours = fields.Float(
        string='Cash Diff Hours', digits=(16, 2),
        help='Actual − Should. >0 over-deducted from salary; <0 cash that should have been deducted.',
    )
    cash_diff_amount = fields.Float(string='Cash Diff Amount', digits=(16, 3))
    wage = fields.Float(digits=(16, 2))
    note = fields.Text()

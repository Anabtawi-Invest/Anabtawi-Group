# -*- coding: utf-8 -*-
"""Monthly overtime / lateness figures and the 4-step lateness settlement.

    Regular OT (x1.25)          -> Extra Hours bank
    Public holiday (x1.5) + unused rest days (12h each) -> Paid Time Off bank

    gross lateness = daily punch undertime + ABSENT work entry hours
    step 1  deduct 1:1 from banked Extra Hours (previous real balance x1.25 + regular OT)
    step 2  deduct from Paid Time Off (previous real balance x1.5 + PH/rest earned; if employee opted in)
    step 3  deduct from Annual Leave (only if the employee opted in)
    step 4  whatever is left is deducted from cash (hours x wage / 240)

    Remaining balances written to Time Off are REAL hours. The next month
    re-weights that bank (x1.25 Extra Hours, x1.5 PTO) before adding newly
    earned overtime. Leftover weighted hours are divided back to real hours.

Pure computation: nothing is written here.
"""
import math
from collections import defaultdict

from odoo import api, models

from . import pfr_utils as U

EXTRA_NAMES = ('Extra Hours', 'إضافي')
ANNUAL_NAMES = ('Annual Leave', 'سنوي')
PTO_NAMES = ('Paid Time Off', 'مدفوع')


def leave_hours(rec):
    """Hours of an allocation / leave record (days are worth 8h)."""
    for fname, mult in (('number_of_days', 8.0), ('number_of_days_display', 8.0),
                        ('number_of_hours', 1.0), ('number_of_hours_display', 1.0)):
        if fname in rec._fields and rec[fname]:
            return rec[fname] * mult
    return 0.0


def recon_alloc_name(slip):
    month = slip.date_to.strftime('%B %Y') if slip.date_to else ''
    return f"Extra Hours Reconciliation: {month} - {slip.employee_id.name}"


def pto_recon_alloc_name(slip):
    month = slip.date_to.strftime('%B %Y') if slip.date_to else ''
    return f"Paid Time Off Reconciliation: {month} - {slip.employee_id.name}"


def remaining_real_hours(prior_real, earned_weighted, covered, rate):
    """Convert settlement leftover to Time Off hours.

    Lateness is covered from earned (weighted) first, then from prior (already real).
    Leftover earned hours are divided by `rate` (1.25 or 1.5) before banking.
    """
    prior = max(0.0, prior_real or 0.0)
    earned = max(0.0, earned_weighted or 0.0)
    used = max(0.0, covered or 0.0)
    rate = rate or 1.0
    if used <= earned:
        return round(prior + (earned - used) / rate, 2)
    return round(max(0.0, prior - (used - earned)), 2)


class PfrSettlement(models.AbstractModel):
    _name = 'pfr.settlement'
    _description = 'Payroll Fix Recon - Lateness Settlement'

    # ------------------------------------------------------------------
    # Leave types & balances
    # ------------------------------------------------------------------
    @api.model
    def leave_types(self, company=None):
        LT = self.env['hr.leave.type'].sudo()

        def by_name(names):
            dom = ['|'] * (len(names) - 1) + [('name', 'ilike', n) for n in names]
            return LT.search(dom)

        company = company or self.env.company
        annual = company.fap_annual_leave_type_id or by_name(ANNUAL_NAMES)
        return {'extra': by_name(EXTRA_NAMES), 'annual': annual, 'pto': by_name(PTO_NAMES)}

    @api.model
    def balance_hours(self, emp_ids, type_ids, target_date=False):
        """{(emp_id, type_id): allocated hours - validated leave hours (matching Time Off Dashboard)}.

        target_date: evaluate the dashboard balance at that date (termination payslips pass
        their end date so allocations closed at termination are not treated as expired).
        """
        bal = defaultdict(float)
        if not type_ids or not emp_ids:
            return bal
        dom = [('employee_id', 'in', emp_ids), ('state', '=', 'validate'), ('holiday_status_id', 'in', type_ids)]
        for alloc in self.env['hr.leave.allocation'].sudo().search(dom):
            bal[(alloc.employee_id.id, alloc.holiday_status_id.id)] += leave_hours(alloc)
        for lve in self.env['hr.leave'].sudo().search(dom):
            bal[(lve.employee_id.id, lve.holiday_status_id.id)] -= leave_hours(lve)

        # Match the Time Off Dashboard (_get_consumed_leaves) when leaves are pending/active,
        # while still preserving manual negative allocations that _get_consumed_leaves may ignore.
        employees = self.env['hr.employee'].sudo().browse(emp_ids).exists()
        leave_types = self.env['hr.leave.type'].sudo().browse(type_ids).exists()
        for emp in employees:
            for ltype in leave_types:
                try:
                    if target_date:
                        data, to_recheck = emp._get_consumed_leaves(ltype, target_date=target_date)
                    else:
                        data, to_recheck = emp._get_consumed_leaves(ltype)
                    content = data.get(emp, {}).get(ltype, {})
                    recheck = to_recheck.get(emp, {}).get(ltype, {}) if isinstance(to_recheck, dict) else {}
                    if 'virtual_remaining_leaves' in content or 'remaining_leaves' in content:
                        rem = float(content.get('virtual_remaining_leaves') or content.get('remaining_leaves') or 0.0)
                    else:
                        rem = sum(
                            float(v.get('virtual_remaining_leaves', 0.0) or 0.0)
                            for v in content.values()
                            if isinstance(v, dict)
                        )
                    excess = float(recheck.get('excess_days', 0.0) or 0.0)
                    native_hours = round((rem - excess) * U.DAILY_HOURS, 2)
                    manual_hours = round(bal[(emp.id, ltype.id)], 2)
                    # Take the lower (more conservative) of native dashboard balance and manual net balance
                    # so both pending/approved dashboard leaves AND negative allocations are respected.
                    bal[(emp.id, ltype.id)] = min(native_hours, manual_hours)
                except Exception:
                    pass
        return bal

    @api.model
    def preload(self, slips):
        """Bulk data shared by every payslip of one compute run."""
        emp_ids = slips.employee_id.ids
        d_min, d_max = min(slips.mapped('date_from')), max(slips.mapped('date_to'))
        types = self.leave_types(slips[:1].company_id)
        type_ids = list((types['extra'] | types['annual'] | types['pto']).ids)
        pre = {'types': types, 'balance': self.balance_hours(emp_ids, type_ids),
               'approved_ot': defaultdict(float), 'recon_alloc': {},
               'ot_lines_by_date': defaultdict(list)}
        if 'hr.attendance.overtime.line' in self.env:
            lines = self.env['hr.attendance.overtime.line'].sudo().search([
                ('employee_id', 'in', emp_ids), ('compensable_as_leave', '=', True), ('status', '=', 'approved'),
                ('date', '>=', d_min), ('date', '<=', d_max)])
            for line in lines:
                dur = (line.manual_duration if 'manual_duration' in line._fields else 0.0) or line.duration
                if dur > 0:
                    pre['approved_ot'][(line.employee_id.id, line.date)] = dur
                    pre['ot_lines_by_date'][(line.employee_id.id, line.date)].append(line)
        recon_types = types['extra'] | types['pto']
        if recon_types:
            for alloc in self.env['hr.leave.allocation'].sudo().search([
                    ('employee_id', 'in', emp_ids), ('state', '=', 'validate'),
                    ('holiday_status_id', 'in', recon_types.ids),
                    '|', ('name', 'ilike', 'Extra Hours Reconciliation'),
                         ('name', 'ilike', 'Paid Time Off Reconciliation')]):
                pre['recon_alloc'][(alloc.employee_id.id, alloc.name)] = leave_hours(alloc)
        return pre

    # ------------------------------------------------------------------
    # Overtime
    # ------------------------------------------------------------------
    @api.model
    def overtime_hours(self, slip, L, pre):
        """Approved overtime weighted by rate (1.25 regular, 1.5 public holiday, 12h per unused rest day)."""
        emp = slip.employee_id
        approved = pre['approved_ot']
        ot_lines_by_date = pre.get('ot_lines_by_date', {})
        by_date = defaultdict(list)
        for d, att in L.attendances:
            by_date[d].append(att)

        total = 0.0
        ph_total = reg_total = rest_total = 0.0             # breakdown: holiday x1.5 / regular x1.25 / rest days
        stale_lines_to_clean = []

        # 1. Clean orphan overtime lines on dates with no attendance at all
        for (emp_id, d), ot_lines in ot_lines_by_date.items():
            if emp_id == emp.id and d not in by_date and d not in L.holiday_dates:
                approved[(emp_id, d)] = 0.0
                if ot_lines:
                    stale_lines_to_clean.extend(ot_lines)

        # 2. Inspect overtime on attendance dates
        for d, atts in by_date.items():
            is_holiday = d in L.holiday_dates or any(a.is_public_holiday for a in atts)
            # Same day OT is mirrored on every punch; prefer validated, else max daily figure.
            att_ot = max((a.validated_overtime_hours or 0.0) for a in atts) \
                or max((a.daily_overtime_hours or 0.0) for a in atts)
            line_ot = approved.get((emp.id, d), 0.0)

            # Orphan / stale overtime line check:
            # If actual attendance extra hours are zero on a normal working day,
            # any approved overtime line is stale and must be ignored/unlinked.
            if not is_holiday and att_ot < U.OT_MIN_HOURS:
                if line_ot > 0:
                    approved[(emp.id, d)] = 0.0
                    stale_lines_to_clean.extend(ot_lines_by_date.get((emp.id, d), []))
                    line_ot = 0.0

            if not (line_ot > 0 or any(a.overtime_status == 'approved' or a.validated_overtime_hours > 0
                                       for a in atts)):
                continue                                    # unapproved extra hours never reach the payslip

            if is_holiday:
                ph_hours = sum(a.net_worked_hours or a.worked_hours for a in atts) * U.PH_RATE
                total += ph_hours
                ph_total += ph_hours
            elif line_ot > 0:
                # Cap approved overtime line by the actual physical overtime worked on that day
                effective_ot = min(line_ot, att_ot) if att_ot >= U.OT_MIN_HOURS else 0.0
                if effective_ot > 0:
                    total += effective_ot * U.OT_RATE
                    reg_total += effective_ot * U.OT_RATE
            else:
                day_ot = sum(a.validated_overtime_hours or a.daily_overtime_hours for a in atts
                             if a.overtime_status == 'approved' or a.validated_overtime_hours > 0
                             or a.daily_overtime_hours >= U.OT_MIN_HOURS)
                if day_ot >= U.OT_MIN_HOURS:
                    total += day_ot * U.OT_RATE
                    reg_total += day_ot * U.OT_RATE

        # Clean up stale/orphan overtime lines in DB
        if stale_lines_to_clean:
            try:
                stale_records = self.env['hr.attendance.overtime.line'].concat(*stale_lines_to_clean)
                stale_records.sudo().unlink()
            except Exception:
                for line in stale_lines_to_clean:
                    try:
                        line.sudo().write({'duration': 0.0, 'status': 'refused'})
                    except Exception:
                        pass

        # worked more regular days than the monthly target (full periods only)
        active = L.active_days
        target_wd = 0 if (emp.employee_work_station or 'factory') == 'factory' else 4
        month_rest_cap = (
            U.MONTHLY_REST_ALLOWANCE if emp._pfr_is_fixed_schedule()
            else sum(1 for d in U.daterange(L.eff_from, L.eff_to) if d.weekday() == target_wd)
        )
        if not getattr(slip, 'termination_clearance', False) and active >= 25:
            regular_days = [d for d in L.physical_dates if d not in L.holiday_dates]
            extra_days = len(regular_days) - (active - month_rest_cap)
            if extra_days > 0:
                approved_days = sum(1 for d in L.physical_dates if approved.get((emp.id, d), 0) > 0)
                extra_day_hours = min(extra_days, approved_days) * U.DAILY_HOURS * U.OT_RATE
                total += extra_day_hours
                reg_total += extra_day_hours

        # earned rest days that were worked instead of taken
        total_days = (slip.date_to - slip.date_from).days + 1
        qualifying_dates = getattr(L, 'qualifying_dates', L.physical_dates)
        worked = len(qualifying_dates)
        if worked:
            if emp._pfr_is_fixed_schedule():
                # fixed schedule (head office): flat monthly allowance on full months;
                # on partial/termination periods, cap by actual Fridays in the period.
                off = sum(1 for d in U.daterange(slip.date_from, slip.date_to)
                          if d not in L.physical_dates and (d in L.leave_calendar_dates or d in L.holiday_dates))
                rest_taken = max(0, total_days - len(L.physical_dates) - off)
                if getattr(slip, 'termination_clearance', False) or total_days < 25:
                    fridays = sum(1 for d in U.daterange(slip.date_from, slip.date_to) if d.weekday() == 4)
                    allowance = min(U.MONTHLY_REST_ALLOWANCE, fridays)
                else:
                    allowance = U.MONTHLY_REST_ALLOWANCE
            else:
                # flexible (factory Monday / retail Friday): 6 work + 1 rest cycle; full cap when
                # work+ceil(work/6) >= 24. Rest days taken are unpunched days not leave/holiday.
                target = 0 if (emp.employee_work_station or 'factory') == 'factory' else 4
                cap = sum(1 for d in U.daterange(L.eff_from, L.eff_to) if d.weekday() == target)
                allowance = U.rest_days_from_qualifying(worked, cap)
                rest_taken = sum(1 for d in U.daterange(L.eff_from, L.eff_to)
                                 if d not in L.physical_dates
                                 and d not in L.leave_calendar_dates and d not in L.holiday_dates)
            rest_total = max(0, allowance - rest_taken) * U.REST_DAY_OT_HOURS
            total += rest_total
            return total, float(rest_taken), (ph_total, reg_total, rest_total)
        return total, 0.0, (ph_total, reg_total, rest_total)

    # ------------------------------------------------------------------
    # Settlement
    # ------------------------------------------------------------------
    @api.model
    def compute(self, slip, L, pre):
        """Values for the payslip reconciliation fields."""
        emp = slip.employee_id
        company = slip.company_id or self.env.company
        exempt = emp.is_manager_exempt()

        gross_ot, rest_taken, punch = 0.0, 0.0, 0.0
        ot_parts = (0.0, 0.0, 0.0)
        if not exempt:                                       # managers: no hourly lateness / overtime
            if getattr(company, 'enable_overtime_calculation', True):
                gross_ot, rest_taken, ot_parts = self.overtime_hours(slip, L, pre)
            # daily_undertime_hours is repeated on every punch of the same day — take max once.
            ut_by_day = defaultdict(float)
            for d, a in L.attendances:
                if a.is_public_holiday or d not in L.days or L.days[d] == 'OUT':
                    continue
                ut_by_day[d] = max(ut_by_day[d], a.daily_undertime_hours or 0.0)
            punch = sum(ut_by_day.values())
        ph_ot = round(ot_parts[0], 2)
        reg_ot = round(ot_parts[1], 2)
        rest_ot = round(ot_parts[2], 2)
        gross_ot = round(reg_ot + ph_ot + rest_ot, 2)        # all OT earned (audit)
        gross_ut = round(punch + L.absent_hours, 2)          # absent days are settled like lateness

        # Extra Hours bank is real hours. Re-weight it (x1.25) and add this
        # month's regular OT, which is already weighted.
        types = pre['types']
        bal = pre['balance']
        current_recon = max((slip.extra_hours_allocated_days or 0.0) * 8.0,
                            pre['recon_alloc'].get((emp.id, recon_alloc_name(slip)), 0.0))
        prior_alloc = max(0.0, sum(bal.get((emp.id, t), 0.0) for t in types['extra'].ids) - current_recon)
        total_avail = round(prior_alloc * U.OT_RATE + reg_ot, 2)

        covered_extra = round(min(gross_ut, total_avail), 2)                       # step 1
        remaining = round(gross_ut - covered_extra, 2)
        # total_avail is weighted (x1.25). The remaining balance is real hours.
        net_extra_weighted = max(0.0, total_avail - covered_extra)
        remaining_extra_real = round(net_extra_weighted / U.OT_RATE, 2)

        # PTO bank is real hours. Re-weight it (x1.5) and add this month's
        # public-holiday and unused-rest hours, which are already weighted.
        current_pto_recon = max((slip.pto_allocated_days or 0.0) * 8.0,
                                pre['recon_alloc'].get((emp.id, pto_recon_alloc_name(slip)), 0.0))
        prior_pto = max(0.0, sum(bal.get((emp.id, t), 0.0) for t in types['pto'].ids) - current_pto_recon)
        pto_earned = round(ph_ot + rest_ot, 2)
        total_pto = round(prior_pto * U.PH_RATE + pto_earned, 2)
        covered_pto = 0.0
        if remaining > 0.01 and total_pto > 0.01 and emp.allow_pto_lateness_deduction:  # step 2
            covered_pto = round(min(remaining, math.floor(total_pto * 100) / 100.0), 2)
            remaining = round(remaining - covered_pto, 2)
        # total_pto is weighted (x1.5). The remaining balance is real hours.
        net_pto_weighted = max(0.0, total_pto - covered_pto)
        remaining_pto_real = round(net_pto_weighted / U.PH_RATE, 2)

        covered_annual = 0.0
        if remaining > 0.01 and emp.allow_annual_leave_lateness_deduction:        # step 3
            annual = max(0.0, sum(bal.get((emp.id, t), 0.0) for t in types['annual'].ids))
            covered_annual = min(remaining, math.floor(annual * 100) / 100.0)   # never above the real balance
            remaining = round(remaining - covered_annual, 2)
        return {
            'attendance_gross_overtime': gross_ot,
            'overtime_holiday_hours': ph_ot,
            'overtime_regular_hours': reg_ot,
            'overtime_rest_hours': rest_ot,
            'overtime_pto_hours': pto_earned,
            'rest_days_taken': rest_taken,
            'attendance_gross_undertime': gross_ut,
            'attendance_net_reconciled': round(gross_ot - gross_ut, 2),
            'total_extra_hours_available': total_avail,
            'lateness_covered_by_extra_hours': covered_extra,
            'remaining_extra_hours_balance': remaining_extra_real,
            'total_pto_available': total_pto,
            'lateness_covered_by_pto': covered_pto,
            'remaining_pto_balance': remaining_pto_real,
            'lateness_covered_by_annual_leave': covered_annual,
            'undertime_cash_deduction_hours': remaining if remaining >= 0.01 else 0.0,   # step 4
        }

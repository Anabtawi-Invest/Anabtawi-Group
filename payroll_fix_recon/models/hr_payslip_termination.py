# -*- coding: utf-8 -*-
"""End-of-service clearance inputs, based on the post-reconciliation balances."""
from odoo import api, fields, models

from . import pfr_utils as U


class HrPayslip(models.Model):
    _inherit = 'hr.payslip'

    def _pfr_is_termination(self):
        self.ensure_one()
        name = (self.struct_id.name or '').lower() if self.struct_id else ''
        return bool(getattr(self, 'termination_clearance', False) or 'termination' in name or 'تيرمنيشن' in name)

    def _pfr_leave_balance_days(self, leave_types, balance_hours):
        """Remaining days of the given leave types at the payslip end date
        (matching Time Off Dashboard including excess_days & negative allocations)."""
        emp = self.employee_id
        bal_days = sum(balance_hours.get((emp.id, t.id), 0.0) for t in leave_types) / U.DAILY_HOURS
        days = 0.0
        got_native = False
        for ltype in leave_types:
            try:
                data, to_recheck = emp._get_consumed_leaves(ltype, target_date=self.date_to)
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
                days += (rem - excess)
                got_native = True
            except Exception:
                pass
        if got_native:
            # If negative allocations exist that _get_consumed_leaves ignored, bal_days will reflect the full net balance
            if bal_days < days and abs(bal_days - days) > 0.001:
                return bal_days
            return days
        return bal_days

    def _pfr_set_input(self, code, quantity, amount):
        itype = self.env['hr.payslip.input.type'].sudo().search([('code', '=', code)], limit=1)
        if not itype:
            try:
                itype = self.env['hr.payslip.input.type'].sudo().create({
                    'code': code,
                    'name': code.replace('_', ' ').title(),
                })
            except Exception:
                return
        Input = self.env['hr.payslip.input']
        vals = {'amount': amount}
        if 'quantity' in Input._fields:
            vals['quantity'] = quantity
        line = self.input_line_ids.filtered(lambda l: l.input_type_id == itype)[:1]
        if line:
            line.sudo().write(vals)
        else:
            self.input_line_ids = [(0, 0, dict(vals, input_type_id=itype.id))]

    def _pfr_apply_termination_inputs(self):
        """Write CLEAR_* inputs at stored (inflated) rates for Other Inputs / salary rules.

        PDF leave boxes divide for display only (PTO / 1.5, Extra Hours / 1.25) in the report
        template — quantity and amount here stay on the full banked figures.
        """
        settlement = self.env['pfr.settlement']
        for slip in self.filtered(lambda s: s.employee_id and s._pfr_is_termination()):
            wage = slip._pfr_wage()
            hourly, daily = wage / U.HOURLY_DIVISOR, wage / U.ANNUAL_DAY_DIVISOR
            types = settlement.leave_types(slip.company_id)
            bal = settlement.balance_hours(
                [slip.employee_id.id], (types['extra'] | types['annual'] | types['pto']).ids,
                target_date=slip.date_to)

            # Remaining Extra Hours balance is in real hours (divided by 1.25).
            # The termination settlement amount is multiplied by 1.25 (U.OT_RATE).
            # If Time Off holds a negative Extra Hours balance, keep it negative so
            # DED_EXTRA_HOURS can deduct it instead of clamping to 0.
            extra = round(slip.remaining_extra_hours_balance or 0.0, 2)
            if extra > 0.0:
                extra_amount = round(extra * U.OT_RATE * hourly, 3)
            else:
                raw_extra_hours = sum(bal.get((slip.employee_id.id, t.id), 0.0) for t in types['extra'])
                if raw_extra_hours < 0.0:
                    extra = round(raw_extra_hours / U.DAILY_HOURS, 2)
                    extra_amount = round(extra * daily, 3)
                else:
                    extra, extra_amount = 0.0, 0.0
            slip._pfr_set_input('CLEAR_EXTRA', extra, extra_amount)

            annual = slip._pfr_leave_balance_days(types['annual'], bal)
            annual = round(annual - (slip.lateness_covered_by_annual_leave or 0.0) / U.DAILY_HOURS, 4)
            if abs(annual) < 0.005:
                annual = 0.0
            slip._pfr_set_input('CLEAR_ANNUAL', annual, round(annual * daily, 3))

            # Remaining PTO balance is in real hours (divided by 1.5).
            # The termination settlement amount is multiplied by 1.5 (U.PH_RATE).
            if 'remaining_pto_balance' in slip._fields:
                pto = max(0.0, round((slip.remaining_pto_balance or 0.0) / U.DAILY_HOURS, 4))
            else:
                pto = slip._pfr_leave_balance_days(types['pto'], bal)
                covered = getattr(slip, 'lateness_covered_by_pto', 0.0) or 0.0
                pto = max(0.0, round(pto - covered / U.DAILY_HOURS, 4))
            slip._pfr_set_input('CLEAR_PTO', pto, round(pto * U.PH_RATE * daily, 3))


class HrLeaveTypeTerminationDashboard(models.Model):
    _inherit = 'hr.leave.type'

    def _pfr_terminated_employee_and_date(self):
        """Return (employee, term_date, term_slip) if the dashboard employee is terminated, else (False, False, False)."""
        emp_id = self.env.context.get('employee_id') or self.env.context.get('default_employee_id')
        Employee = self.env['hr.employee'].sudo().with_context(active_test=False)
        emp = Employee.browse(emp_id).exists() if emp_id else self.env.user.employee_id.sudo()
        if not emp:
            return False, False, False
        emp = emp[:1]
        is_term = (
            not emp.active
            or getattr(emp, 'profile_employment_status', None) == 'terminated'
            or bool(getattr(emp, 'departure_date', False))
        )
        term_slip = self.env['hr.payslip'].sudo().with_context(active_test=False).search([
            ('employee_id', '=', emp.id),
            ('state', '!=', 'cancel'),
        ], order='date_to desc, id desc', limit=5).filtered(lambda s: s._pfr_is_termination())[:1]
        if term_slip:
            is_term = True
        if not is_term:
            return False, False, False
        term_date = (
            (term_slip.date_to if term_slip else False)
            or getattr(emp, 'departure_date', False)
            or fields.Date.context_today(self)
        )
        return emp, term_date, term_slip

    @api.model
    def get_allocation_data_request(self, target_date=None, hidden_allocations=True):
        res = super().get_allocation_data_request(
            target_date=target_date, hidden_allocations=hidden_allocations,
        )
        if not res:
            return res
        emp, term_date, term_slip = self._pfr_terminated_employee_and_date()
        if not emp:
            return res

        settlement = self.env['pfr.settlement'].sudo()
        types = settlement.leave_types(emp.company_id or self.env.company)
        annual_ids = set(types['annual'].ids)
        extra_ids = set(types['extra'].ids)
        pto_ids = set(types['pto'].ids)
        all_ids = list(annual_ids | extra_ids | pto_ids)
        if not all_ids:
            return res

        bal = settlement.balance_hours([emp.id], all_ids, target_date=term_date)

        # Compute exact termination balances (in days) matching the termination payslip
        annual_days = sum(bal.get((emp.id, tid), 0.0) for tid in annual_ids) / U.DAILY_HOURS
        if term_slip:
            covered_annual = getattr(term_slip, 'lateness_covered_by_annual_leave', 0.0) or 0.0
            annual_days = round(annual_days - covered_annual / U.DAILY_HOURS, 2)
        else:
            annual_days = round(annual_days, 2)

        if term_slip and 'remaining_extra_hours_balance' in term_slip._fields:
            extra_days = round((term_slip.remaining_extra_hours_balance or 0.0) / U.DAILY_HOURS, 2)
        else:
            extra_days = round(sum(bal.get((emp.id, tid), 0.0) for tid in extra_ids) / U.DAILY_HOURS, 2)

        if term_slip and 'remaining_pto_balance' in term_slip._fields:
            pto_days = round((term_slip.remaining_pto_balance or 0.0) / U.DAILY_HOURS, 2)
        else:
            pto_days = round(sum(bal.get((emp.id, tid), 0.0) for tid in pto_ids) / U.DAILY_HOURS, 2)

        for item in res:
            if not isinstance(item, (list, tuple)) or len(item) < 4 or not isinstance(item[1], dict):
                continue
            lt_id = item[3]
            unit = item[2]
            if lt_id in annual_ids:
                val_days = annual_days
            elif lt_id in extra_ids:
                val_days = extra_days
            elif lt_id in pto_ids:
                val_days = pto_days
            else:
                continue
            val = round(val_days * U.DAILY_HOURS, 2) if unit == 'hour' else val_days
            item[1]['virtual_remaining_leaves'] = val
            item[1]['remaining_leaves'] = val
        return res


# -*- coding: utf-8 -*-
import base64
import io
import logging
import re
from collections import defaultdict
from datetime import date, timedelta

from dateutil.relativedelta import relativedelta

from odoo import api, fields, models, _
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

try:
    import openpyxl
except ImportError:  # pragma: no cover
    openpyxl = None

ANNUAL_NAMES = ('Annual Leave', 'سنوي')
ZERO_EPS = 0.0001
DAILY_HOURS = 8.0

ALLOC_CTX = dict(
    mail_create_nolog=True,
    mail_notrack=True,
    tracking_disable=True,
    leave_fast_create=True,
    mail_activity_automation_skip=True,
    pfr_allow_terminated_leave=True,
)


_TASHKEEL_RE = re.compile(r'[\u064B-\u065F\u0670\u06D6-\u06ED]')
# Normalize common Arabic letter variants / typos so Excel names can match Odoo.
_AR_TRANS = str.maketrans({
    'أ': 'ا', 'إ': 'ا', 'آ': 'ا', 'ٱ': 'ا',
    'ى': 'ي', 'ئ': 'ي', 'ؤ': 'و',
    'ة': 'ه',
    'ـ': '',
    'ذ': 'د',  # دوابي / ذوابي
    'ظ': 'ط',
    'ض': 'ص',
    'گ': 'ك',
    'پ': 'ب',
    'چ': 'ج',
})


def _norm_name(name):
    """Normalize English/Arabic names for matching (spaces, case, Arabic variants)."""
    if not name:
        return ''
    text = str(name).strip()
    text = _TASHKEEL_RE.sub('', text)
    text = text.translate(_AR_TRANS)
    text = re.sub(r'\s+', ' ', text)
    return text.casefold()


def _level_start(ref_date, level):
    """Return the calendar date when this accrual level becomes active."""
    count = int(level.start_count or 0)
    start_type = (level.start_type or 'year').lower()
    if not count:
        return ref_date
    if start_type.startswith('year'):
        return ref_date + relativedelta(years=count)
    if start_type.startswith('month'):
        return ref_date + relativedelta(months=count)
    if start_type.startswith('day'):
        return ref_date + relativedelta(days=count)
    return ref_date + relativedelta(years=count)


def _daily_added_days(level):
    """Convert level frequency/value into a per-calendar-day day amount."""
    value = float(level.added_value or 0.0)
    if value <= 0:
        return 0.0
    vtype = (level.added_value_type or 'day').lower()
    if vtype.startswith('hour'):
        value = value / DAILY_HOURS
    freq = (level.frequency or 'daily').lower()
    if freq in ('hourly', 'hour'):
        # treat as hours-per-day already converted above if hour type; uncommon
        return value
    if freq in ('daily', 'day'):
        return value
    if freq in ('weekly', 'week'):
        return value / 7.0
    if freq in ('monthly', 'month', 'bimonthly'):
        return value / 30.0
    if freq in ('yearly', 'year', 'annually'):
        return value / 365.0
    return value


class LeaveBalanceReconRun(models.Model):
    _name = 'leave.balance.recon.run'
    _description = 'Annual Leave Balance Reconciliation Run'
    _order = 'id desc'

    name = fields.Char(required=True, default=lambda self: _('Annual Leave Recon %s') % fields.Date.context_today(self))
    state = fields.Selection([
        ('draft', 'Draft'),
        ('computed', 'Computed'),
        ('done', 'Done'),
    ], default='draft', required=True, copy=False)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    excel_file = fields.Binary(string='Excel File', attachment=False)
    excel_filename = fields.Char()
    accrual_start_date = fields.Date(
        string='Accrual Start Date',
        required=True,
        default=lambda self: date(fields.Date.context_today(self).year, 8, 1),
        help='Opening Excel balance is as of the day before this date. Accrual is counted from this date.',
    )
    as_of_date = fields.Date(
        string='As Of Date',
        required=True,
        default=fields.Date.context_today,
    )
    leave_type_id = fields.Many2one(
        'hr.leave.type', string='Annual Leave Type', required=True,
        default=lambda self: self._default_leave_type(),
    )
    accrual_plan_id = fields.Many2one(
        'hr.leave.accrual.plan', string='Accrual Plan', required=True,
        default=lambda self: self._default_accrual_plan(),
    )
    flag_payslip_month = fields.Date(
        string='Flag Payslip Month',
        required=True,
        default=lambda self: date(2026, 11, 1),
        help='Payslips whose date_to falls in this month are checked for cash lateness (red rows).',
    )
    line_ids = fields.One2many('leave.balance.recon.line', 'run_id', string='Lines')
    line_count = fields.Integer(compute='_compute_line_count')
    unmatched_count = fields.Integer(compute='_compute_line_count')
    nov_cash_count = fields.Integer(compute='_compute_line_count')

    @api.model
    def _default_leave_type(self):
        company = self.env.company
        annual = getattr(company, 'fap_annual_leave_type_id', False)
        if annual:
            return annual
        LeaveType = self.env['hr.leave.type'].sudo()
        found = LeaveType.search(['|', ('name', 'ilike', 'Annual Leave'), ('name', 'ilike', 'سنوي')], limit=1)
        return found

    @api.model
    def _default_accrual_plan(self):
        Plan = self.env['hr.leave.accrual.plan'].sudo()
        plan = Plan.search([('name', 'ilike', 'Annual Leave Monthly Accrual')], limit=1)
        return plan or Plan.search([], limit=1)

    @api.depends('line_ids', 'line_ids.employee_id', 'line_ids.nov_cash_lateness')
    def _compute_line_count(self):
        for run in self:
            run.line_count = len(run.line_ids)
            run.unmatched_count = len(run.line_ids.filtered(lambda l: not l.employee_id))
            run.nov_cash_count = len(run.line_ids.filtered('nov_cash_lateness'))

    def action_compute(self):
        self.ensure_one()
        if not openpyxl:
            raise UserError(_("The Python package 'openpyxl' is required to read Excel files."))
        if not self.excel_file:
            raise UserError(_("Please upload an Excel file with Employee Name and Start Balance."))
        if self.as_of_date < self.accrual_start_date:
            raise UserError(_("As Of Date must be on or after Accrual Start Date."))
        if not self.leave_type_id or not self.accrual_plan_id:
            raise UserError(_("Leave type and accrual plan are required."))

        rows = self._parse_excel()
        if not rows:
            raise UserError(_("No data rows found in the Excel file."))

        self.line_ids.unlink()
        # Include all companies / inactive: Excel often has Arabic names across companies.
        employees = self.env['hr.employee'].with_context(active_test=False).sudo().search([])
        # Index English name and Arabic name (name_arabic) so Excel can use either.
        by_name = defaultdict(list)
        for emp in employees:
            keys = {_norm_name(emp.name)}
            if 'name_arabic' in emp._fields and emp.name_arabic:
                keys.add(_norm_name(emp.name_arabic))
            for key in keys:
                if key and emp not in by_name[key]:
                    by_name[key].append(emp)

        settlement = self.env['pfr.settlement'].sudo()
        flag_year = self.flag_payslip_month.year
        flag_month = self.flag_payslip_month.month
        month_start = date(flag_year, flag_month, 1)
        if flag_month == 12:
            month_end = date(flag_year + 1, 1, 1) - timedelta(days=1)
        else:
            month_end = date(flag_year, flag_month + 1, 1) - timedelta(days=1)

        Payslip = self.env['hr.payslip'].sudo()
        line_vals = []
        for excel_name, start_balance in rows:
            emp, note = self._match_employee(excel_name, by_name)

            accrued = taken = should = current = diff = 0.0
            nov_cash = False
            nov_hours = 0.0
            if emp:
                accrued = self._compute_accrued_days(emp, self.accrual_start_date, self.as_of_date)
                taken = self._compute_taken_days(emp, self.accrual_start_date, self.as_of_date)
                should = start_balance + accrued - taken
                bal_hours = settlement.balance_hours(
                    [emp.id], self.leave_type_id.ids, target_date=self.as_of_date
                ).get((emp.id, self.leave_type_id.id), 0.0)
                current = bal_hours / DAILY_HOURS
                diff = should - current
                if abs(diff) < ZERO_EPS:
                    diff = 0.0

                slips = Payslip.search([
                    ('employee_id', '=', emp.id),
                    ('date_to', '>=', month_start),
                    ('date_to', '<=', month_end),
                    ('state', 'not in', ('cancel',)),
                ], order='id desc', limit=1)
                if slips and 'undertime_cash_deduction_hours' in slips._fields:
                    nov_hours = float(slips.undertime_cash_deduction_hours or 0.0)
                    nov_cash = nov_hours >= 0.01

                # Explain exactly where Diff comes from.
                note = _(
                    'Should = Excel %(excel).4f + Accrued %(accrued).4f - Taken %(taken).4f = %(should).4f; '
                    'Current (Odoo) = %(current).4f; '
                    'Diff = Should - Current = %(diff).4f'
                    '%(cash)s'
                ) % {
                    'excel': start_balance,
                    'accrued': accrued,
                    'taken': taken,
                    'should': should,
                    'current': current,
                    'diff': diff,
                    'cash': (
                        _(' | Nov cash lateness hours = %.2f') % nov_hours
                        if nov_cash else ''
                    ),
                }

            line_vals.append({
                'run_id': self.id,
                'excel_name': excel_name,
                'employee_id': emp.id if emp else False,
                'start_balance': start_balance,
                'accrued_days': round(accrued, 4),
                'taken_days': round(taken, 4),
                'should_days': round(should, 4) if emp else 0.0,
                'current_days': round(current, 4) if emp else 0.0,
                'diff_days': round(diff, 4) if emp else 0.0,
                'nov_cash_lateness': nov_cash,
                'nov_cash_lateness_hours': round(nov_hours, 2),
                'note': note,
                'state': 'computed' if emp else 'error',
            })

        self.env['leave.balance.recon.line'].create(line_vals)
        self.state = 'computed'
        return self._action_open_form()

    def _match_employee(self, excel_name, by_name):
        """Match Excel Arabic/English name to hr.employee. Returns (employee|False, note)."""
        key = _norm_name(excel_name)
        matches = list(by_name.get(key, []))
        if len(matches) == 1:
            return matches[0], ''
        if len(matches) > 1:
            return False, _('Multiple employees match this name; skipped')

        # Fallback: DB search on name / name_arabic (handles leftover spacing/punctuation).
        Employee = self.env['hr.employee'].with_context(active_test=False).sudo()
        domain = ['|', ('name', 'ilike', excel_name)]
        if 'name_arabic' in Employee._fields:
            domain = ['|', ('name_arabic', 'ilike', excel_name)] + domain
        found = Employee.search(domain, limit=5)
        # Prefer exact normalized equality among ilike hits
        exact = found.filtered(
            lambda e: _norm_name(e.name) == key
            or ('name_arabic' in e._fields and _norm_name(e.name_arabic) == key)
        )
        if len(exact) == 1:
            return exact[0], ''
        if len(exact) > 1:
            return False, _('Multiple employees match this name; skipped')
        if len(found) == 1:
            return found[0], ''
        if len(found) > 1:
            return False, _('Multiple employees match this name; skipped')
        return False, _('Employee not found')

    def _parse_excel(self):
        self.ensure_one()
        data = base64.b64decode(self.excel_file)
        wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=True)
        ws = wb.active
        rows_iter = ws.iter_rows(values_only=True)
        try:
            header = next(rows_iter)
        except StopIteration:
            return []

        name_idx = bal_idx = None
        for i, cell in enumerate(header or []):
            label = _norm_name(cell)
            if not label:
                continue
            if name_idx is None and (
                'name' in label or 'employee' in label or 'موظف' in label
                or 'اسم' in label or 'العربي' in label
            ):
                name_idx = i
            if bal_idx is None and (
                'balance' in label or 'start' in label or 'opening' in label
                or 'رصيد' in label or 'افتتاح' in label or label in ('days', 'day')
            ):
                bal_idx = i
        if name_idx is None:
            name_idx = 0
        if bal_idx is None:
            bal_idx = 1

        rows = []
        for row in rows_iter:
            if not row or name_idx >= len(row):
                continue
            name = row[name_idx]
            if name is None or str(name).strip() == '':
                continue
            bal_raw = row[bal_idx] if bal_idx < len(row) else 0
            try:
                bal = float(bal_raw or 0.0)
            except (TypeError, ValueError):
                raise UserError(_("Invalid start balance for %s: %s") % (name, bal_raw))
            rows.append((str(name).strip(), bal))
        return rows

    def _contract_ref_date(self, employee):
        """Milestone reference = employee contract start (Odoo 19: no hr_contract module)."""
        emp = employee.sudo()
        # Same helper used by accrual plans (hr.employee)
        if hasattr(emp, '_get_contract_dates'):
            try:
                contract_start, _end = emp._get_contract_dates(self.accrual_start_date)
                if contract_start:
                    return contract_start
            except Exception:
                _logger.debug("leave_balance_recon: _get_contract_dates failed for emp %s", emp.id, exc_info=True)
        if hasattr(emp, '_get_all_contract_dates'):
            try:
                periods = emp._get_all_contract_dates() or []
                starts = [p[0] for p in periods if p and p[0]]
                if starts:
                    return min(starts)
            except Exception:
                _logger.debug("leave_balance_recon: _get_all_contract_dates failed for emp %s", emp.id, exc_info=True)
        for fname in ('first_contract_date', 'contract_date_start', 'joining_date', 'hire_date'):
            if fname in emp._fields and emp[fname]:
                return emp[fname]
        version = getattr(emp, 'version_id', False) or getattr(emp, 'current_version_id', False)
        if version:
            for fname in ('date_start', 'contract_date_start', 'date_version'):
                if fname in version._fields and version[fname]:
                    return version[fname]
        if 'contract_id' in emp._fields and emp.contract_id:
            c = emp.contract_id
            for fname in ('date_start', 'date_from'):
                if fname in c._fields and c[fname]:
                    return c[fname]
        if emp.create_date:
            return emp.create_date.date()
        return self.accrual_start_date

    def _level_for_date(self, levels, ref_date, on_date):
        active = levels[0] if levels else False
        for level in levels:
            if on_date >= _level_start(ref_date, level):
                active = level
            else:
                break
        return active

    def _compute_accrued_days(self, employee, date_from, date_to):
        """Sum daily accrual from date_from..date_to using plan levels + yearly caps."""
        self.ensure_one()
        plan = self.accrual_plan_id
        levels = plan.level_ids.sorted(lambda l: (l.start_count or 0, l.sequence or 0, l.id))
        if not levels:
            return 0.0
        ref = self._contract_ref_date(employee)
        yearly = defaultdict(float)
        total = 0.0
        day = date_from
        while day <= date_to:
            level = self._level_for_date(levels, ref, day)
            if not level:
                day += timedelta(days=1)
                continue
            add = _daily_added_days(level)
            if add <= 0:
                day += timedelta(days=1)
                continue
            year_key = day.year
            if getattr(level, 'cap_accrued_time_yearly', False):
                cap = float(getattr(level, 'maximum_leave_yearly', 0.0) or 0.0)
                vtype = (level.added_value_type or 'day').lower()
                if vtype.startswith('hour'):
                    cap = cap / DAILY_HOURS
                if cap > 0:
                    remaining_cap = max(0.0, cap - yearly[year_key])
                    add = min(add, remaining_cap)
            if add > 0:
                yearly[year_key] += add
                total += add
            day += timedelta(days=1)
        return total

    def _compute_taken_days(self, employee, date_from, date_to):
        leaves = self.env['hr.leave'].sudo().search([
            ('employee_id', '=', employee.id),
            ('holiday_status_id', '=', self.leave_type_id.id),
            ('state', '=', 'validate'),
            ('request_date_from', '>=', date_from),
            ('request_date_from', '<=', date_to),
        ])
        return sum(float(l.number_of_days or 0.0) for l in leaves)

    def action_create_all_allocations(self):
        self.ensure_one()
        lines = self.line_ids.filtered(
            lambda l: l.employee_id and not l.allocation_id and abs(l.diff_days) >= ZERO_EPS
        )
        if not lines:
            raise UserError(_("No pending differences to allocate."))
        for line in lines:
            line._create_correction_allocation()
        if not self.line_ids.filtered(
            lambda l: l.employee_id and not l.allocation_id and abs(l.diff_days) >= ZERO_EPS
        ):
            self.state = 'done'
        return self._action_open_form()

    def _action_open_form(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Leave Balance Recon'),
            'res_model': 'leave.balance.recon.run',
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'current',
        }


class LeaveBalanceReconLine(models.Model):
    _name = 'leave.balance.recon.line'
    _description = 'Annual Leave Balance Reconciliation Line'
    _order = 'nov_cash_lateness desc, abs_diff_days desc, id'

    run_id = fields.Many2one('leave.balance.recon.run', required=True, ondelete='cascade')
    excel_name = fields.Char(string='Excel Name', required=True)
    employee_id = fields.Many2one('hr.employee', string='Employee')
    start_balance = fields.Float(string='Excel Start', digits=(16, 4))
    accrued_days = fields.Float(string='Accrued', digits=(16, 4))
    taken_days = fields.Float(string='Taken Since Start', digits=(16, 4))
    should_days = fields.Float(string='Should', digits=(16, 4))
    current_days = fields.Float(string='Current', digits=(16, 4))
    diff_days = fields.Float(string='Diff', digits=(16, 4))
    abs_diff_days = fields.Float(compute='_compute_abs_diff', store=True, digits=(16, 4))
    nov_cash_lateness = fields.Boolean(string='Nov Cash Lateness')
    nov_cash_lateness_hours = fields.Float(string='Nov Cash Hours', digits=(16, 2))
    note = fields.Text(string='Note')
    allocation_id = fields.Many2one('hr.leave.allocation', string='Correction Allocation', copy=False)
    state = fields.Selection([
        ('computed', 'Computed'),
        ('done', 'Allocated'),
        ('error', 'Error'),
        ('skipped', 'Skipped'),
    ], default='computed')

    @api.depends('diff_days')
    def _compute_abs_diff(self):
        for line in self:
            line.abs_diff_days = abs(line.diff_days or 0.0)

    def action_create_allocation(self):
        for line in self:
            line._create_correction_allocation()
        return True

    def _create_correction_allocation(self):
        self.ensure_one()
        if self.allocation_id:
            return self.allocation_id
        if not self.employee_id:
            raise UserError(_("Cannot create allocation: employee not matched for %s.") % self.excel_name)
        if abs(self.diff_days) < ZERO_EPS:
            self.state = 'skipped'
            return False

        run = self.run_id
        Alloc = self.env['hr.leave.allocation'].sudo()
        name = _('Leave Balance Recon %s (diff %s)') % (
            fields.Date.to_string(run.as_of_date),
            round(self.diff_days, 4),
        )
        vals = {
            'name': name,
            'employee_id': self.employee_id.id,
            'holiday_status_id': run.leave_type_id.id,
            'number_of_days': round(self.diff_days, 4),
            'date_from': run.as_of_date,
        }
        if 'holiday_type' in Alloc._fields:
            vals['holiday_type'] = 'employee'
        if 'allocation_type' in Alloc._fields:
            vals['allocation_type'] = 'regular'
        if 'state' in Alloc._fields:
            # create as confirm then validate
            pass

        alloc = Alloc.with_context(**ALLOC_CTX).create(vals)
        self._validate_allocation(alloc)
        self.allocation_id = alloc.id
        self.state = 'done'
        return alloc

    def _validate_allocation(self, alloc):
        alloc = alloc.sudo()
        if alloc.state == 'validate':
            return alloc
        try:
            if hasattr(alloc, 'action_approve'):
                alloc.action_approve()
                alloc.invalidate_recordset()
                if alloc.state == 'validate1' and hasattr(alloc, '_action_validate'):
                    alloc._action_validate()
        except Exception:
            _logger.exception("[leave_balance_recon] allocation %s approve failed, forcing validate", alloc.id)
        if alloc.state != 'validate':
            alloc.with_context(tracking_disable=True, mail_notrack=True).write({'state': 'validate'})
        return alloc

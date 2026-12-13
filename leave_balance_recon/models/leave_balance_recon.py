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

try:
    import xlrd
except ImportError:  # pragma: no cover
    xlrd = None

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
    export_file = fields.Binary(string='Exported Excel', attachment=False, copy=False)
    export_filename = fields.Char(copy=False)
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

        self.month_line_ids.unlink()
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
        types = settlement.leave_types(self.company_id)
        flag_year = self.flag_payslip_month.year
        flag_month = self.flag_payslip_month.month
        month_start = date(flag_year, flag_month, 1)
        if flag_month == 12:
            month_end = date(flag_year + 1, 1, 1) - timedelta(days=1)
        else:
            month_end = date(flag_year, flag_month + 1, 1) - timedelta(days=1)

        Payslip = self.env['hr.payslip'].sudo()
        Line = self.env['leave.balance.recon.line']
        Month = self.env['leave.balance.recon.month']
        for row in rows:
            excel_name = row['name']
            start_balance = row['annual']
            # Excel Extra/PTO openings are DAYS (like Annual); settlement banks use real hours.
            excel_extra_days = row['extra']
            excel_pto_days = row['pto']
            excel_extra = excel_extra_days * DAILY_HOURS
            excel_pto = excel_pto_days * DAILY_HOURS
            emp, note = self._match_employee(excel_name, by_name)

            # --- Annual Leave Diff (UNCHANGED formula) ---
            accrued = taken = should = current = diff = 0.0
            nov_cash = False
            nov_hours = 0.0
            should_extra = current_extra = diff_extra = 0.0
            should_pto = current_pto = diff_pto = 0.0
            cash_h_total = cash_amt_total = 0.0
            month_payloads = []

            if emp:
                # Stop annual accrual / taken / replay at termination (same idea as
                # anabtawi_payrun_status_filter._close_accrual_allocations).
                emp_end = self._employee_recon_end_date(emp, self.as_of_date)
                term_note = ''
                if emp_end < self.as_of_date:
                    term_note = _(' | Accrual/replay stopped at termination %s') % fields.Date.to_string(emp_end)

                accrued = self._compute_accrued_days(emp, self.accrual_start_date, emp_end)
                taken = self._compute_taken_days(emp, self.accrual_start_date, emp_end)
                should = start_balance + accrued - taken
                bal_hours = settlement.balance_hours(
                    [emp.id], self.leave_type_id.ids, target_date=emp_end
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

                # Aug→Nov settlement replay for cash only (capped at termination).
                # Extra/PTO *bank Diff* uses Excel opening vs Odoo Current — not replay earnings.
                month_payloads, _replay_extra, _replay_pto = self._replay_employee_months(
                    emp, start_balance, excel_extra, excel_pto, until_date=emp_end,
                )
                try:
                    from odoo.addons.payroll_fix_recon.models.pfr_utils import PH_RATE
                except Exception:
                    PH_RATE = 1.5
                if types.get('extra'):
                    current_extra = sum(
                        settlement.balance_hours([emp.id], types['extra'].ids, target_date=emp_end).values()
                    )
                if types.get('pto'):
                    current_pto = sum(
                        settlement.balance_hours([emp.id], types['pto'].ids, target_date=emp_end).values()
                    )
                # Should Extra/PTO = ending bank after Aug→Nov replay (earned OT/PTO
                # minus manual leaves & lateness settlement coverage), capped at emp_end.
                should_extra = round(_replay_extra, 4)
                should_pto = round(_replay_pto, 4)
                diff_extra = round(should_extra - current_extra, 4)
                diff_pto = round(should_pto - current_pto, 4)
                if abs(diff_extra) < ZERO_EPS:
                    diff_extra = 0.0
                if abs(diff_pto) < ZERO_EPS:
                    diff_pto = 0.0
                cash_h_total = round(sum(m.get('cash_diff_hours', 0.0) for m in month_payloads), 2)
                cash_amt_total = round(sum(m.get('cash_diff_amount', 0.0) for m in month_payloads), 3)

                note = _(
                    'Annual: Should = Excel %(excel).4f + Accrued %(accrued).4f - Taken %(taken).4f = %(should).4f; '
                    'Current = %(current).4f; Diff = %(diff).4f | '
                    'Extra Diff = %(de).4f | '
                    'PTO Diff = %(dp).4f | '
                    'Cash Diff Aug–Nov = %(ch).2fh / %(ca).3f'
                    '%(cash)s'
                ) % {
                    'excel': start_balance,
                    'accrued': accrued,
                    'taken': taken,
                    'should': should,
                    'current': current,
                    'diff': diff,
                    'de': diff_extra,
                    'dp': diff_pto,
                    'ch': cash_h_total,
                    'ca': cash_amt_total,
                    'cash': (
                        (_(' | Nov actual cash lateness = %.2fh') % nov_hours if nov_cash else '')
                        + term_note
                    ),
                }

            line = Line.create({
                'run_id': self.id,
                'excel_name': excel_name,
                'employee_id': emp.id if emp else False,
                'start_balance': start_balance,
                'excel_extra_hours': excel_extra_days,  # stored as Excel days (label: Excel Extra Days)
                'excel_pto_hours': excel_pto_days,      # stored as Excel days (label: Excel PTO Days)
                'accrued_days': round(accrued, 4),
                'taken_days': round(taken, 4),
                'should_days': round(should, 4) if emp else 0.0,
                'current_days': round(current, 4) if emp else 0.0,
                'diff_days': round(diff, 4) if emp else 0.0,
                'should_extra_hours': round(should_extra, 4) if emp else 0.0,
                'current_extra_hours': round(current_extra, 4) if emp else 0.0,
                'diff_extra_hours': round(diff_extra, 4) if emp else 0.0,
                'should_pto_hours': round(should_pto, 4) if emp else 0.0,
                'current_pto_hours': round(current_pto, 4) if emp else 0.0,
                'diff_pto_hours': round(diff_pto, 4) if emp else 0.0,
                'cash_diff_hours_total': cash_h_total if emp else 0.0,
                'cash_diff_amount_total': cash_amt_total if emp else 0.0,
                'nov_cash_lateness': nov_cash,
                'nov_cash_lateness_hours': round(nov_hours, 2),
                'note': note,
                'state': 'computed' if emp else 'error',
            })
            for mvals in month_payloads:
                Month.create(dict(mvals, run_id=self.id, line_id=line.id))

        self.state = 'computed'
        return self._action_open_form()

    def _employee_recon_end_date(self, employee, default_end):
        """Cap accrual/replay at termination date (contract end) when employee is terminated."""
        emp = employee.sudo()
        term = None
        status = getattr(emp, 'profile_employment_status', None)
        if status == 'terminated' and hasattr(emp, '_get_termination_end_date'):
            try:
                term = emp._get_termination_end_date()
            except Exception:
                _logger.debug("leave_balance_recon: _get_termination_end_date failed for %s", emp.id, exc_info=True)
        if not term:
            version = getattr(emp, 'version_id', False) or getattr(emp, 'current_version_id', False)
            if version:
                for fname in ('contract_date_end', 'date_end', 'departure_date'):
                    if fname in version._fields and version[fname]:
                        term = version[fname]
                        break
        if not term:
            for fname in ('departure_date', 'resign_date', 'last_work_date', 'contract_date_end'):
                if fname in emp._fields and emp[fname]:
                    term = emp[fname]
                    break
        # A later contract end must not add accrual after payroll and the accrual
        # allocation have already stopped. Wafa's contract end is 20 Nov, while
        # her last payslip and accrual allocation stop on 20 Oct.
        if status == 'terminated':
            slip = self.env['hr.payslip'].sudo().search([
                ('employee_id', '=', emp.id),
                ('state', '!=', 'cancel'),
                ('date_to', '!=', False),
            ], order='date_to desc, id desc', limit=1)
            if slip and slip.date_to and (not term or slip.date_to < term):
                term = slip.date_to
            accrual = self.env['hr.leave.allocation'].sudo().search([
                ('employee_id', '=', emp.id),
                ('allocation_type', '=', 'accrual'),
                ('state', '=', 'validate'),
                ('date_to', '!=', False),
            ], order='date_to asc, id asc', limit=1)
            if accrual and accrual.date_to and (not term or accrual.date_to < term):
                term = accrual.date_to
        if term and term < default_end:
            return term
        return default_end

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
        domain = [('name', 'ilike', excel_name)]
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
        """Parse Excel (.xlsx or .xls) rows as dicts: name, annual (days), extra (days), pto (days).

        Headers (any language):
          - Employee Name / Emp Name / الاسم
          - Annual Start / سنوية
          - Extra Hours Start / Overtime
          - PTO Start / بدل عطل
        Extra and PTO openings are in DAYS (same as Annual); converted to hours (×8) in replay.
        Legacy 2-column sheets (Name + Annual) still work; Extra/PTO default to 0.
        """
        self.ensure_one()
        data = base64.b64decode(self.excel_file)
        is_xls = data[:8] == b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1' or (
            (self.excel_filename or '').lower().endswith('.xls')
            and not (self.excel_filename or '').lower().endswith('.xlsx')
        )
        if is_xls:
            if not xlrd:
                raise UserError(_(
                    "This is an older .xls file. Install 'xlrd' on the server or save the file as .xlsx."
                ))
            wb = xlrd.open_workbook(file_contents=data)
            sh = wb.sheet_by_index(0)
            all_rows = [
                [sh.cell_value(r, c) for c in range(sh.ncols)]
                for r in range(sh.nrows)
            ]
            rows_iter = iter(all_rows)
        else:
            if not openpyxl:
                raise UserError(_("The Python package 'openpyxl' is required to read .xlsx files."))
            wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=True)
            ws = wb.active
            rows_iter = ws.iter_rows(values_only=True)

        header = None
        for candidate in rows_iter:
            if candidate and any(c is not None and str(c).strip() != '' for c in candidate):
                header = candidate
                break
        if not header:
            return []

        name_idx = annual_idx = extra_idx = pto_idx = None
        for i, cell in enumerate(header or []):
            label = _norm_name(cell)
            if not label:
                continue
            if name_idx is None and (
                'name' in label or 'employee' in label or 'موظف' in label
                or 'اسم' in label or 'العربي' in label
            ):
                name_idx = i
                continue
            if extra_idx is None and (
                'extra' in label or 'overtime' in label or 'اضاف' in label or 'إضاف' in label
            ):
                extra_idx = i
                continue
            if pto_idx is None and (
                'pto' in label or 'paid time' in label or 'مدفوع' in label
                or 'time off' in label or 'بدل عطل' in label or 'عطل' in label
            ):
                pto_idx = i
                continue
            if annual_idx is None and (
                'annual' in label or 'سنو' in label or 'balance' in label
                or 'start' in label or 'opening' in label or 'رصيد' in label
                or 'افتتاح' in label or label in ('days', 'day')
            ):
                annual_idx = i
        if name_idx is None:
            name_idx = 0
        if annual_idx is None:
            annual_idx = 1

        def _num(val, label, emp_name):
            try:
                return float(val or 0.0)
            except (TypeError, ValueError):
                raise UserError(_("Invalid %s for %s: %s") % (label, emp_name, val))

        rows = []
        for row in rows_iter:
            if not row or name_idx >= len(row):
                continue
            name = row[name_idx]
            if name is None or str(name).strip() == '':
                continue
            emp_name = str(name).strip()
            if _norm_name(emp_name) in ('total', 'grand total', 'property total', 'المجموع'):
                continue
            annual = _num(row[annual_idx] if annual_idx < len(row) else 0, _('Annual'), emp_name)
            extra = _num(row[extra_idx] if extra_idx is not None and extra_idx < len(row) else 0, _('Extra'), emp_name)
            pto = _num(row[pto_idx] if pto_idx is not None and pto_idx < len(row) else 0, _('PTO'), emp_name)
            rows.append({'name': emp_name, 'annual': annual, 'extra': extra, 'pto': pto})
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

    def action_export_excel(self):
        """Export recon lines to Excel; highlight rows over-deducted in cash in red."""
        self.ensure_one()
        if not openpyxl:
            raise UserError(_("The Python package 'openpyxl' is required to export Excel files."))
        if not self.line_ids:
            raise UserError(_("No lines to export. Click Compute first."))

        from openpyxl.styles import Alignment, Font, PatternFill

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = 'Annual Leave Recon'

        headers = [
            'Employee Name',
            'Current Annual Leave',
            'Should Be',
            'Difference',
            'Over-Deducted Cash Hours',
            'Over-Deducted Cash Amount',
        ]
        ws.append(headers)

        header_fill = PatternFill(start_color='1F4E78', end_color='1F4E78', fill_type='solid')
        header_font = Font(bold=True, color='FFFFFF')
        red_fill = PatternFill(start_color='FFC7CE', end_color='FFC7CE', fill_type='solid')
        red_font = Font(color='9C0006')

        for col_idx in range(1, len(headers) + 1):
            cell = ws.cell(row=1, column=col_idx)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal='center', vertical='center')

        for line in self.line_ids:
            emp_name = line.employee_id.name if line.employee_id else (line.excel_name or '')
            cash_h = float(getattr(line, 'cash_diff_hours_total', 0.0) or 0.0)
            cash_amt = float(getattr(line, 'cash_diff_amount_total', 0.0) or 0.0)
            over_deducted = cash_h > 0.01

            row_vals = [
                emp_name,
                round(line.current_days or 0.0, 4),
                round(line.should_days or 0.0, 4),
                round(line.diff_days or 0.0, 4),
                round(cash_h, 2),
                round(cash_amt, 3),
            ]
            ws.append(row_vals)
            row_idx = ws.max_row

            for col_idx, fmt in ((2, '0.0000'), (3, '0.0000'), (4, '0.0000'), (5, '0.00'), (6, '0.000')):
                ws.cell(row=row_idx, column=col_idx).number_format = fmt

            if over_deducted:
                for col_idx in range(1, len(headers) + 1):
                    cell = ws.cell(row=row_idx, column=col_idx)
                    cell.fill = red_fill
                    cell.font = red_font

        ws.freeze_panes = 'A2'
        for col in ws.columns:
            max_len = max((len(str(c.value or '')) for c in col), default=10)
            ws.column_dimensions[col[0].column_letter].width = min(max(max_len + 3, 14), 48)

        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)

        safe_name = re.sub(r'[^A-Za-z0-9._-]+', '_', self.name or 'leave_balance_recon').strip('_')
        filename = f'{safe_name}.xlsx'
        self.write({
            'export_file': base64.b64encode(buf.getvalue()),
            'export_filename': filename,
        })
        return {
            'type': 'ir.actions.act_url',
            'url': (
                f'/web/content?model={self._name}&id={self.id}'
                f'&field=export_file&filename_field=export_filename&download=true'
            ),
            'target': 'self',
        }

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

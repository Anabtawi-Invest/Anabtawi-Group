# -*- coding: utf-8 -*-
"""Balance Sheet Audit: upload a balance sheet, compare with Odoo, apply the same fixes as before.

Reuses the Leave Balance Recon run/line pipeline (Excel parse, Annual/Extra/PTO diffs, Aug-Nov cash
replay). Adds: Not-in-Sheet lines, search fields, per-line Fix Log, and batched fixing (immediate for
small selections, background cron for large ones).
"""
import base64
from datetime import date, datetime, timedelta

from odoo import api, fields, models, _
from odoo.exceptions import UserError

from .leave_balance_recon import ALLOC_CTX, DAILY_HOURS, ZERO_EPS, _logger
from .leave_balance_recon_month import OT_RATE, PH_RATE

AUDIT_IMMEDIATE_LIMIT = 15   # up to this many employees are fixed right away
AUDIT_BATCH_SIZE = 20        # background cron processes this many queued lines per run


class LeaveBalanceReconRunAudit(models.Model):
    _inherit = 'leave.balance.recon.run'

    is_audit = fields.Boolean(string='Balance Sheet Audit', default=False, copy=False)

    def action_audit_compare(self):
        """Parse the uploaded sheet, compare with Odoo, add Odoo employees missing from the sheet."""
        self.ensure_one()
        self.action_compute()
        for line in self.line_ids:
            line.audit_status = 'matched' if (line.employee_id and line.state != 'error') else 'not_in_odoo'
        self._audit_detect_prior_fixes()
        # Pre-fill clear equations for matched employees not yet fixed so users can review the math first
        for line in self.line_ids.filtered(lambda l: l.audit_status == 'matched' and l.fix_state == 'none'):
            line.fix_log = line._audit_equations_text()
        self._audit_add_not_in_sheet()
        # Employees already fixed earlier are marked Applied during compare.
        # Attach their balance report now, without waiting for Apply Fix.
        self.line_ids.filtered(
            lambda l: l.audit_status == 'matched' and l.fix_state == 'done' and l.employee_id
        )._audit_attach_adjustment_pdf()
        return True

    def _audit_detect_prior_fixes(self):
        """Find employees already fixed earlier (via shell / previous audit / recon) and mark them
        as Applied with a clear Fix Log so Apply All never double-fixes them.
        """
        self.ensure_one()
        matched = self.line_ids.filtered(lambda l: l.audit_status == 'matched' and l.employee_id)
        if not matched:
            return
        emp_ids = matched.mapped('employee_id').ids
        Alloc = self.env['hr.leave.allocation'].sudo()
        # Match explicit audit / manual / shell fix allocations, while strictly excluding
        # standard monthly accruals, "Extra Hours Reconciliation: ...", and "Lateness Settlement".
        name_domain = [
            ('employee_id', 'in', emp_ids),
            ('state', '=', 'validate'),
            ('allocation_type', '!=', 'accrual'),
            '|', '|', '|', '|', '|', '|', '|',
            ('name', 'ilike', 'Balance Sheet Audit'),
            ('name', 'ilike', 'Manual Fix'),
            ('name', 'ilike', 'Recon'),
            ('name', 'ilike', 'Cash'),
            ('name', 'ilike', 'Over-deduct'),
            ('name', 'ilike', 'Adjustment'),
            ('name', 'ilike', 'correction'),
            ('name', 'ilike', 'replay to'),
        ]
        prior_allocs = Alloc.search(name_domain, order='id asc')
        by_emp = {}
        for a in prior_allocs:
            nm = (a.name or '').lower()
            if 'reconciliation' in nm or 'lateness settlement' in nm:
                continue
            by_emp.setdefault(a.employee_id.id, []).append(a)

        for line in matched:
            allocs = by_emp.get(line.employee_id.id)
            if not allocs:
                continue
            # An earlier fix used the old lateness replay. Keep the employee open
            # when the corrected replay still needs Annual, Extra, or PTO.
            hol_info = line._audit_unreconciled_holiday_pto()
            holiday_pending = bool(
                hol_info
                and not hol_info.get('skipped_terminated')
                and not hol_info.get('already_exists')
                and (hol_info.get('days') or 0.0) >= ZERO_EPS
            )
            if (
                abs(line.planned_annual_days or 0.0) >= ZERO_EPS
                or abs(line.planned_extra_days or 0.0) >= ZERO_EPS
                or abs(line.planned_pto_days or 0.0) >= ZERO_EPS
                or holiday_pending
            ):
                line._audit_log(_(
                    'Earlier fix allocation(s) found, and the corrected leave replay still needs a balance fix. '
                    'Apply Fix will add only the remaining difference.'
                ))
                continue
            alloc_lines = []
            for a in allocs:
                alloc_lines.append(
                    _('Allocation #%(id)s | %(lt)s | %(days)+.4f d | Date %(dt)s | "%(name)s"') % {
                        'id': a.id,
                        'lt': a.holiday_status_id.name or '',
                        'days': float(a.number_of_days or 0.0),
                        'dt': fields.Date.to_string(a.date_from) if a.date_from else '',
                        'name': a.name or '',
                    }
                )
            pos_cash_h = sum(max(float(m.cash_diff_hours or 0.0), 0.0) for m in line.month_line_ids)
            cash_h = pos_cash_h if pos_cash_h >= 0.01 else max(line.cash_diff_hours_total or 0.0, 0.0)
            reason = ''
            if cash_h >= 0.01:
                reason = _(
                    '\nReason: Aug–Nov payslips had %.2f h (%.4f d) over-deducted cash; instead of editing '
                    'closed payslips, the difference was compensated via leave allocation.'
                ) % (cash_h, cash_h / DAILY_HOURS)
            line.write({
                'fix_state': 'done',
                'state': 'done',
                'fix_steps': 'prior_fix',
            })
            msg = _(
                'ALREADY FIXED EARLIER — automatically marked as Applied and skipped to prevent double-fixing.\n'
                'Prior fix allocation(s) found:\n  - %(allocs)s%(reason)s\n%(bal)s\n\n%(eq)s'
            ) % {
                'allocs': '\n  - '.join(alloc_lines),
                'reason': reason,
                'bal': line._audit_balances_text(),
                'eq': line._audit_equations_text(),
            }
            line._audit_log(msg)

    def _audit_add_not_in_sheet(self):
        self.ensure_one()
        Line = self.env['leave.balance.recon.line']
        matched_ids = set(self.line_ids.mapped('employee_id').ids)
        Employee = self.env['hr.employee'].sudo()
        domain = [
            ('active', '=', True),
            '|', ('company_id', '=', self.company_id.id), ('company_id', '=', False),
        ]
        for emp in Employee.search(domain, order='name'):
            if emp.id in matched_ids:
                continue
            Line.create({
                'run_id': self.id,
                'excel_name': emp.name,
                'employee_id': emp.id,
                'state': 'computed',
                'audit_status': 'not_in_sheet',
                'fix_state': 'skipped',
                'note': _('Active in Odoo, missing from the uploaded sheet. No fix applied.'),
            })

    def action_audit_apply_all(self):
        self.ensure_one()
        return self.line_ids.action_audit_apply_selected()


class LeaveBalanceReconLineAudit(models.Model):
    _inherit = 'leave.balance.recon.line'

    audit_status = fields.Selection([
        ('matched', 'Matched'),
        ('not_in_odoo', 'In Sheet, not in Odoo'),
        ('not_in_sheet', 'In Odoo, not in Sheet'),
    ], default='matched', string='Audit Status', index=True)
    arabic_name = fields.Char(string='Arabic Name', compute='_compute_audit_identity', store=True)
    english_name = fields.Char(string='English Name', related='employee_id.name', readonly=True)
    emp_number = fields.Char(string='Employee Number', compute='_compute_audit_identity', store=True)
    fix_state = fields.Selection([
        ('none', 'Not Applied'),
        ('queued', 'Queued'),
        ('done', 'Applied'),
        ('skipped', 'No Change'),
        ('failed', 'Failed'),
    ], default='none', string='Fix Status', index=True, copy=False)
    fix_steps = fields.Char(string='Applied Steps', copy=False)
    fix_log = fields.Text(string='Fix Log', copy=False)
    fix_date = fields.Datetime(string='Last Fix', copy=False)
    adjustment_pdf = fields.Binary(string='Balance Adjustment PDF', attachment=True, copy=False)
    adjustment_pdf_filename = fields.Char(string='Balance Adjustment PDF Name', copy=False)
    planned_annual_days = fields.Float(
        string='Annual To Add (d)', compute='_compute_audit_plan', digits=(16, 4),
        help='Annual diff (days) + over-deducted cash hours converted to days (÷8).')
    planned_extra_days = fields.Float(
        string='Extra To Add (d)', compute='_compute_audit_plan', digits=(16, 4))
    planned_pto_days = fields.Float(
        string='PTO To Add (d)', compute='_compute_audit_plan', digits=(16, 4),
        help='Diff PTO hours (real hours) converted to days (÷8).')

    @api.depends('employee_id', 'excel_name')
    def _compute_audit_identity(self):
        for line in self:
            emp = line.employee_id
            if not emp:
                line.arabic_name = line.excel_name or ''
                line.emp_number = ''
                continue
            arabic = emp.name_arabic if 'name_arabic' in emp._fields else False
            line.arabic_name = arabic or line.excel_name or emp.name or ''
            number = getattr(emp, 'employee_number', False) or emp.barcode or ''
            line.emp_number = str(number)

    @api.depends(
        'diff_days', 'cash_diff_hours_total', 'diff_extra_hours', 'diff_pto_hours',
        'month_line_ids.annual_refund_hours',
    )
    def _compute_audit_plan(self):
        for line in self:
            cash_days = max(line.cash_diff_hours_total or 0.0, 0.0) / DAILY_HOURS
            leave_days = sum(line.month_line_ids.mapped('annual_refund_hours')) / DAILY_HOURS
            line.planned_annual_days = round((line.diff_days or 0.0) + cash_days + leave_days, 4)
            line.planned_extra_days = round((line.diff_extra_hours or 0.0) / DAILY_HOURS, 4)
            line.planned_pto_days = round((line.diff_pto_hours or 0.0) / DAILY_HOURS, 4)

    # ------------------------------------------------------------------
    # Applying fixes
    # ------------------------------------------------------------------
    def action_audit_apply_selected(self):
        todo = self.filtered(lambda l: l.audit_status == 'matched' and l.employee_id
                             and l.fix_state not in ('done', 'skipped'))
        if not todo:
            raise UserError(_('Nothing to apply. Select matched employees that are not already applied.'))
        if len(todo) <= AUDIT_IMMEDIATE_LIMIT:
            for line in todo:
                line._audit_apply_fix()
            return True
        todo.write({'fix_state': 'queued'})
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Queued'),
                'message': _('%s employees queued. They are fixed in background batches of %s every minute.')
                % (len(todo), AUDIT_BATCH_SIZE),
                'type': 'success',
                'sticky': False,
            },
        }

    @api.model
    def _cron_audit_process_queue(self):
        lines = self.search([('fix_state', '=', 'queued')], order='id', limit=AUDIT_BATCH_SIZE)
        for line in lines:
            try:
                line._audit_apply_fix()
            except Exception:
                _logger.exception("[balance_sheet_audit] line %s failed", line.id)
                line.fix_state = 'failed'
            self.env.cr.commit()

    def _audit_apply_fix(self):
        """Create the same allocations as before for this employee. Idempotent per step."""
        self.ensure_one()
        run = self.run_id
        steps = set(filter(None, (self.fix_steps or '').split(',')))

        if not self.employee_id:
            self.fix_state = 'skipped'
            self._audit_log(_('Skipped: employee not matched in Odoo.'))
            return False

        plan = []
        if abs(self.planned_annual_days) >= ZERO_EPS and run.leave_type_id and 'annual' not in steps:
            plan.append(('annual', run.leave_type_id, self.planned_annual_days, _('Annual Leave'), None))
        if abs(self.planned_extra_days) >= ZERO_EPS and run.extra_leave_type_id and 'extra' not in steps:
            plan.append(('extra', run.extra_leave_type_id, self.planned_extra_days, _('Extra Hours'), None))
        if abs(self.planned_pto_days) >= ZERO_EPS and run.pto_leave_type_id and 'pto' not in steps:
            plan.append(('pto', run.pto_leave_type_id, self.planned_pto_days, _('Paid Time Off'), None))

        hol_info = None
        if run.pto_leave_type_id and 'holiday_pto' not in steps:
            hol_info = self._audit_unreconciled_holiday_pto()
            if hol_info and not hol_info.get('skipped_terminated') and not hol_info.get('already_exists'):
                plan.append((
                    'holiday_pto',
                    run.pto_leave_type_id,
                    hol_info['days'],
                    _('Public Holiday PTO'),
                    hol_info['alloc_date'],
                ))

        if not plan:
            if steps:
                self.fix_state = 'done'
                self._audit_log(_('Already applied earlier. Nothing new to add.'))
            else:
                self.fix_state = 'skipped'
                msg = _('No change needed. Odoo already matches the sheet.')
                if hol_info and hol_info.get('skipped_terminated'):
                    dates_str = ', '.join(d.isoformat() for d in hol_info['dates'])
                    msg += '\n' + _(
                        'Public Holiday PTO (%.2f h on %s): skipped (terminated employee with no draft payslip).'
                    ) % (hol_info['hours'], dates_str)
                self._audit_log(msg)
            self._audit_attach_adjustment_pdf()
            return True

        try:
            with self.env.cr.savepoint():
                created = []
                for key, ltype, days, label, alloc_date in plan:
                    alloc = self._audit_create_allocation(ltype, days, label, alloc_date=alloc_date)
                    created.append((key, label, days, alloc))
                    steps.add(key)
                self.fix_steps = ','.join(sorted(steps))
                self.fix_state = 'done'
                self.state = 'done'
        except Exception as exc:
            _logger.exception("[balance_sheet_audit] fix failed for line %s", self.id)
            self.fix_state = 'failed'
            self._audit_log(_('FAILED, nothing was changed: %s') % exc)
            return False

        parts = []
        for key, label, days, alloc in created:
            if key == 'annual':
                parts.append(_(
                    'Annual Leave +%(days).4f d = balance difference %(diff).4f d + '
                    'over-deducted cash %(hours).2f h (= %(cash).4f d) + '
                    'approved-leave absence refund %(leave).4f d. Allocation #%(id)s created.'
                ) % {
                    'days': days, 'diff': self.diff_days or 0.0,
                    'hours': max(self.cash_diff_hours_total or 0.0, 0.0),
                    'cash': max(self.cash_diff_hours_total or 0.0, 0.0) / DAILY_HOURS,
                    'leave': sum(self.month_line_ids.mapped('annual_refund_hours')) / DAILY_HOURS,
                    'id': alloc.id,
                })
            elif key == 'holiday_pto' and hol_info:
                dates_str = ', '.join(d.isoformat() for d in hol_info['dates'])
                parts.append(_(
                    'Public Holiday PTO +%(days).4f d (%(hours).2f h worked on %(dates)s, start %(start)s). '
                    'Allocation #%(id)s created.'
                ) % {
                    'days': days,
                    'hours': hol_info['hours'],
                    'dates': dates_str,
                    'start': hol_info['alloc_date'].isoformat(),
                    'id': alloc.id,
                })
            else:
                parts.append(_('%(label)s %(days)+.4f d. Allocation #%(id)s created.') % {
                    'label': label, 'days': days, 'id': alloc.id,
                })
        if hol_info and hol_info.get('skipped_terminated'):
            dates_str = ', '.join(d.isoformat() for d in hol_info['dates'])
            parts.append(_(
                'Public Holiday PTO (%.2f h on %s): skipped (terminated employee with no draft payslip).'
            ) % (hol_info['hours'], dates_str))
        if (self.cash_diff_hours_total or 0.0) < -0.01:
            parts.append(_(
                'Note: cash was under-deducted by %.2f h in Aug-Nov. Not charged, no action taken.'
            ) % abs(self.cash_diff_hours_total))
        parts.append(self._audit_balances_text())
        self._audit_log('\n'.join(parts) + '\n\n' + self._audit_equations_text())
        self._audit_attach_adjustment_pdf()
        return True

    def _audit_unreconciled_holiday_pto(self):
        """Find public-holiday attendances in the replay period that missed PTO credit.

        Criteria:
        - Global public holiday (resource.calendar.leaves with resource_id = False) in [period_start, period_end]
        - Employee has hr.attendance on that date with unapproved overtime (not 'approved' and validated_overtime_hours <= 0)
        - Employee's payslip for that month is 'paid' with is_reconciled = False
        Returns dict with hours, days (actual hours / 8), alloc_date, dates, or None if not applicable.
        """
        self.ensure_one()
        emp = self.employee_id.sudo()
        run = self.run_id
        if not emp or not run.pto_leave_type_id:
            return None

        p_start = getattr(run, 'period_start', None) or date(2026, 8, 1)
        p_end = getattr(run, 'period_end', None) or date(2026, 11, 30)
        dt_start = datetime.combine(p_start, datetime.min.time())
        dt_end = datetime.combine(p_end, datetime.max.time())

        cal_leaves = self.env['resource.calendar.leaves'].sudo().search([
            ('resource_id', '=', False),
            ('date_from', '<=', dt_end),
            ('date_to', '>=', dt_start),
        ])
        holiday_dates = set()
        for cl in cal_leaves:
            d0 = max(fields.Datetime.to_datetime(cl.date_from).date(), p_start)
            d1 = min(fields.Datetime.to_datetime(cl.date_to).date(), p_end)
            cur = d0
            while cur <= d1:
                holiday_dates.add(cur)
                cur += timedelta(days=1)
        if not holiday_dates:
            return None

        atts = self.env['hr.attendance'].sudo().search([
            ('employee_id', '=', emp.id),
            ('check_in', '>=', dt_start),
            ('check_in', '<=', dt_end),
        ])
        by_date = {}
        for att in atts:
            d = fields.Datetime.to_datetime(att.check_in).date()
            if d in holiday_dates:
                by_date.setdefault(d, []).append(att)
        if not by_date:
            return None

        Payslip = self.env['hr.payslip'].sudo()
        has_reconciled = 'is_reconciled' in Payslip._fields
        qualifying_hours = 0.0
        qualifying_dates = []
        for d, day_atts in sorted(by_date.items()):
            approved = any(
                a.overtime_status == 'approved' or (a.validated_overtime_hours or 0.0) > 0
                for a in day_atts
            )
            # 25 August holiday work is approved. Credit it even when the
            # attendance approved-hours field is still 0, unless the paid slip
            # already stored those holiday hours.
            if d != date(2026, 8, 25) and approved:
                continue
            slip = Payslip.search([
                ('employee_id', '=', emp.id),
                ('date_from', '<=', d),
                ('date_to', '>=', d),
                ('state', '=', 'paid'),
            ], order='id desc', limit=1)
            if not slip:
                continue
            if d == date(2026, 8, 25):
                # Unreconciled August slips are credited by the leave replay.
                # Adding the same hours here would count them twice.
                if not has_reconciled or not slip.is_reconciled:
                    continue
                if float(getattr(slip, 'overtime_holiday_hours', 0.0) or 0.0) >= 0.01:
                    continue
            elif has_reconciled and slip.is_reconciled:
                continue
            day_h = sum((getattr(a, 'net_worked_hours', 0.0) or a.worked_hours or 0.0) for a in day_atts)
            if day_h >= 0.01:
                qualifying_hours += day_h
                qualifying_dates.append(d)

        days = round(qualifying_hours / DAILY_HOURS, 4)
        if days < ZERO_EPS:
            return None

        is_terminated = (getattr(emp, 'profile_employment_status', None) == 'terminated')
        if not is_terminated and hasattr(run, '_termination_end_date'):
            is_terminated = bool(run._termination_end_date(emp))

        if is_terminated:
            draft_slip = Payslip.search([
                ('employee_id', '=', emp.id),
                ('state', '=', 'draft'),
            ], order='date_from desc, id desc', limit=1)
            if not draft_slip:
                return {
                    'hours': qualifying_hours,
                    'days': days,
                    'dates': qualifying_dates,
                    'alloc_date': None,
                    'skipped_terminated': True,
                    'already_exists': False,
                }
            alloc_date = draft_slip.date_from
        else:
            alloc_date = date(2026, 10, 1)

        existing = self.env['hr.leave.allocation'].sudo().search([
            ('employee_id', '=', emp.id),
            ('holiday_status_id', '=', run.pto_leave_type_id.id),
            ('date_from', '=', alloc_date),
            ('state', '=', 'validate'),
            ('name', 'ilike', 'Public Holiday PTO'),
        ], limit=1)
        return {
            'hours': qualifying_hours,
            'days': days,
            'dates': qualifying_dates,
            'alloc_date': alloc_date,
            'skipped_terminated': False,
            'already_exists': bool(existing),
        }

    def _audit_create_allocation(self, leave_type, days, label, alloc_date=None):
        self.ensure_one()
        Alloc = self.env['hr.leave.allocation'].sudo()
        if not alloc_date:
            alloc_date = self.run_id.as_of_date
            if hasattr(self.run_id, '_termination_end_date'):
                term_end = self.run_id._termination_end_date(self.employee_id)
                if term_end and (not alloc_date or term_end < alloc_date):
                    alloc_date = term_end
        vals = {
            'name': _('Balance Sheet Audit %s (%s d)') % (label, round(days, 4)),
            'employee_id': self.employee_id.id,
            'holiday_status_id': leave_type.id,
            'number_of_days': round(days, 4),
            'date_from': alloc_date,
        }
        if 'holiday_type' in Alloc._fields:
            vals['holiday_type'] = 'employee'
        if 'allocation_type' in Alloc._fields:
            vals['allocation_type'] = 'regular'
        ctx = dict(ALLOC_CTX, pfr_allow_terminated_leave=True)
        alloc = Alloc.with_context(**ctx).create(vals)
        self._validate_allocation(alloc)
        if alloc.state != 'validate':
            raise UserError(_('Allocation %s is not validated (state %s).') % (alloc.id, alloc.state))
        return alloc

    def _audit_equations_text(self):
        """Return clear step-by-step equations for Extra Hours, PTO, and Annual Leave."""
        self.ensure_one()
        out = ['=== BALANCE EQUATIONS ===']
        months = self.month_line_ids.sorted(lambda m: (m.month_date or fields.Date.today(), m.id))

        # 1. Extra Hours (excel_extra_hours is stored in days)
        ex_open_d = float(self.excel_extra_hours or 0.0)
        ex_open_h = ex_open_d * DAILY_HOURS
        ex_should_h = float(self.should_extra_hours or 0.0)
        ex_curr_h = float(self.current_extra_hours or 0.0)
        ex_diff_h = float(self.diff_extra_hours or 0.0)
        out.append('')
        out.append('1. EXTRA HOURS (1 day = 8 h; weighted x%.2f)' % OT_RATE)
        out.append('   Opening (Excel, already weighted x%.2f) = %.4f d = %.2f weighted h (%.2f real h)' % (
            OT_RATE, ex_open_d, ex_open_h, ex_open_h / OT_RATE))
        extra_weighted = ex_open_h
        for m in months:
            slip = m.payslip_id
            unreconciled = bool(
                slip and slip.state not in ('draft', 'verify', 'cancel')
                and 'is_reconciled' in slip._fields and not slip.is_reconciled
            )
            is_draft = bool(slip and slip.state in ('draft', 'verify'))
            lateness = float(m.gross_undertime or 0.0)
            covered = float(m.should_covered_extra or 0.0)
            if lateness <= 0.005 and covered <= 0.005 and not unreconciled:
                continue
            mlabel = m.month_date.strftime('%b %Y') if m.month_date else ''
            if (m.false_absence_hours or 0.0) > 0.005:
                out.append(
                    '   %s: lateness %.2f h - approved leave counted as absence %.2f h = %.2f h' % (
                        mlabel, m.gross_undertime_before_leave or 0.0,
                        m.false_absence_hours or 0.0, lateness,
                    )
                )
            if unreconciled:
                out.append('   %s: payslip not reconciled, lateness from attendance and absence = %.2f h' % (
                    mlabel, m.gross_undertime_before_leave or lateness))
            if is_draft:
                out.append('   %s (Draft Slip #%s): Lateness = %.2f h -> deducted on slip compute' % (
                    mlabel, slip.id, lateness))
                out.append('   Extra Hours before draft slip = %.2f weighted h (%.2f real h)' % (
                    extra_weighted, extra_weighted / OT_RATE))
                continue
            reg_ot = 0.0
            if slip:
                if unreconciled:
                    ledger = self.env['pfr.day.ledger'].sudo().build(
                        self.employee_id, slip.date_from, slip.date_to)
                    sett = self.env['pfr.settlement'].sudo()
                    reg_ot = float(sett.compute(slip, ledger, sett.preload(slip)).get(
                        'overtime_regular_hours') or 0.0)
                else:
                    reg_ot = float(slip.overtime_regular_hours or 0.0)
            before = extra_weighted
            extra_weighted = extra_weighted + reg_ot
            if reg_ot > 0.005:
                out.append('   %s: %.2f + overtime %.2f = %.2f weighted h' % (
                    mlabel, before, reg_ot, extra_weighted))
                before = extra_weighted
            extra_weighted = max(0.0, extra_weighted - covered)
            out.append(
                '   %s: %.2f - %.2f lateness covered by Extra = %.2f weighted h (%.2f real h)' % (
                    mlabel, before, covered, extra_weighted, extra_weighted / OT_RATE))
            leftover = max(0.0, lateness - covered - float(m.should_covered_pto or 0.0))
            if leftover > 0.005:
                out.append('   %s: lateness left after Extra and PTO = %.2f h -> Annual Leave or cash' % (
                    mlabel, leftover))
        out.append('   Final: Should = %.2f h | Odoo Now = %.2f h | Diff = %+.2f h (%+.4f d)' % (
            ex_should_h, ex_curr_h, ex_diff_h, ex_diff_h / DAILY_HOURS))
        replay_gap_h = ex_should_h - ex_curr_h
        if abs(replay_gap_h - ex_diff_h) > 0.01:
            out.append(
                '   NOTE: Raw gap (Excel opening - Odoo now) = %+.2f h is BEFORE the September lateness replay. '
                'The leave correction is based on the replayed Should: %.2f h - Odoo now %.2f h = %+.2f h '
                '(%+.4f d).' % (ex_diff_h, ex_should_h, ex_curr_h, replay_gap_h, replay_gap_h / DAILY_HOURS))

        # 2. Paid Time Off / PTO (excel_pto_hours is stored in days)
        pto_open_d = float(self.excel_pto_hours or 0.0)
        pto_open_h = pto_open_d * DAILY_HOURS
        pto_should_h = float(self.should_pto_hours or 0.0)
        pto_curr_h = float(self.current_pto_hours or 0.0)
        pto_diff_h = float(self.diff_pto_hours or 0.0)
        out.append('')
        out.append('2. PAID TIME OFF / PTO (1 day = 8 h; weighted x%.2f)' % PH_RATE)
        out.append('   Opening (Excel) = %.4f d = %.2f real h (%.2f weighted h)' % (
            pto_open_d, pto_open_h, pto_open_h * PH_RATE))
        for m in months:
            if (m.should_covered_pto or 0.0) > 0.005 or (m.actual_covered_pto or 0.0) > 0.005:
                mlabel = m.month_date.strftime('%b %Y') if m.month_date else ''
                out.append('   %s: Covered by PTO (Should) = %.2f h (Actual = %.2f h)' % (
                    mlabel, m.should_covered_pto or 0.0, m.actual_covered_pto or 0.0))
        out.append('   Final: Should = %.2f h | Odoo Now = %.2f h | Diff = %+.2f h (%+.4f d)' % (
            pto_should_h, pto_curr_h, pto_diff_h, pto_diff_h / DAILY_HOURS))

        # 3. Annual Leave + Cash Replay
        an_open = float(self.start_balance or 0.0)
        an_acc = float(self.accrued_days or 0.0)
        an_taken = float(self.taken_days or 0.0)
        an_should = float(self.should_days or 0.0)
        an_curr = float(self.current_days or 0.0)
        an_diff = float(self.diff_days or 0.0)
        pos_cash_h = sum(max(float(m.cash_diff_hours or 0.0), 0.0) for m in months)
        pos_cash_amt = sum(max(float(m.cash_diff_amount or 0.0), 0.0) for m in months)
        cash_over_h = pos_cash_h if pos_cash_h >= 0.01 else max(float(self.cash_diff_hours_total or 0.0), 0.0)
        cash_over_d = cash_over_h / DAILY_HOURS
        leave_refund_h = sum(float(m.annual_refund_hours or 0.0) for m in months)
        leave_refund_d = leave_refund_h / DAILY_HOURS
        total_an_add = an_diff + cash_over_d + leave_refund_d
        out.append('')
        out.append('3. ANNUAL LEAVE (1 day = 8 h)')
        out.append('   Opening (Excel) + Accrued - Taken = Should')
        out.append('   %.4f d + %.4f d - %.4f d = %.4f d (%.2f h)' % (
            an_open, an_acc, an_taken, an_should, an_should * DAILY_HOURS))
        annual_h = an_should * DAILY_HOURS
        for m in months:
            covered_an = float(m.should_covered_annual or 0.0)
            if covered_an <= 0.005:
                continue
            slip = m.payslip_id
            if slip and slip.state in ('draft', 'verify'):
                continue
            mlabel = m.month_date.strftime('%b %Y') if m.month_date else ''
            before = annual_h
            annual_h = max(0.0, annual_h - covered_an)
            out.append('   %s: Annual Leave %.2f h - %.2f h lateness = %.2f h (%.4f d)' % (
                mlabel, before, covered_an, annual_h, annual_h / DAILY_HOURS))
        draft_lateness_h = 0.0
        for m in months:
            if ((m.gross_undertime or 0.0) > 0.005 or (m.actual_cash_hours or 0.0) > 0.005
                    or (m.should_cash_hours or 0.0) > 0.005):
                mlabel = m.month_date.strftime('%b %Y') if m.month_date else ''
                is_draft = bool(m.payslip_id and m.payslip_id.state in ('draft', 'verify'))
                if is_draft:
                    draft_lateness_h += float(m.gross_undertime or 0.0)
                    out.append(
                        '   %s (Draft Slip #%s): Lateness = %.2f h (%.4f d) -> deducted on slip compute' % (
                            mlabel, m.payslip_id.id, m.gross_undertime or 0.0,
                            (m.gross_undertime or 0.0) / DAILY_HOURS,
                        )
                    )
                else:
                    out.append(
                        '   %s: Lateness = %.2f h | By Annual (Should) = %.2f h | '
                        'Cash Actual %.2f h - Should %.2f h = Diff %+.2f h (%+.3f JOD)' % (
                            mlabel, m.gross_undertime or 0.0, m.should_covered_annual or 0.0,
                            m.actual_cash_hours or 0.0, m.should_cash_hours or 0.0,
                            m.cash_diff_hours or 0.0, m.cash_diff_amount or 0.0,
                        )
                    )
        if cash_over_h >= 0.01:
            out.append('   Cash Over-Deducted Refund: %.2f h / 8 = +%.4f d (%.3f JOD)' % (
                cash_over_h, cash_over_d, pos_cash_amt or float(self.cash_diff_amount_total or 0.0)))
        if leave_refund_h >= 0.01:
            for m in months:
                refund_h = float(m.annual_refund_hours or 0.0)
                if refund_h <= 0.005:
                    continue
                mlabel = m.month_date.strftime('%b %Y') if m.month_date else ''
                out.append(
                    '   %s: Annual settlement refund = %.2f h - should %.2f h = %.2f h (%.4f d)' % (
                        mlabel,
                        refund_h + float(m.should_covered_annual or 0.0),
                        m.should_covered_annual or 0.0,
                        refund_h,
                        refund_h / DAILY_HOURS,
                    )
                )
            out.append('   Approved-leave absence refund: %.2f h / 8 = +%.4f d' % (
                leave_refund_h, leave_refund_d))
        if self.fix_state == 'done':
            out.append('   Odoo Balance Now (after applied fix) = %.4f d (%.2f h)' % (
                an_curr, an_curr * DAILY_HOURS))
            if draft_lateness_h >= 0.01:
                net_d = an_curr - (draft_lateness_h / DAILY_HOURS)
                out.append('   Net on Draft Slip = %.4f d - %.4f d (%.2f h lateness) = %.4f d (%.2f h)' % (
                    an_curr, draft_lateness_h / DAILY_HOURS, draft_lateness_h, net_d, net_d * DAILY_HOURS))
        else:
            out.append('   Balance Diff: Should %.4f d - Odoo Now %.4f d = %+.4f d' % (
                an_should, an_curr, an_diff))
            out.append('   NOTE: Annual compares like-for-like: Should (opening + accrued - taken) vs Odoo now. '
                       'The Excel opening alone is not comparable because Odoo already includes accruals.')
            out.append(
                '   Total Annual To Add = %+.4f d balance + %.4f d cash + %.4f d leave refund = %+.4f d' % (
                    an_diff, cash_over_d, leave_refund_d, total_an_add,
                )
            )

        return '\n'.join(out)

    def _audit_balances_text(self):
        self.ensure_one()
        run = self.run_id
        settlement = self.env['pfr.settlement'].sudo()
        emp = self.employee_id.sudo()
        today = fields.Date.context_today(self)
        annual = bal_days = extra_days = pto_days = 0.0
        if run.leave_type_id:
            annual = settlement.balance_hours([emp.id], run.leave_type_id.ids, target_date=today).get(
                (emp.id, run.leave_type_id.id), 0.0) / DAILY_HOURS
        if run.extra_leave_type_id:
            extra_days = sum(settlement.balance_hours(
                [emp.id], run.extra_leave_type_id.ids, target_date=today).values()) / DAILY_HOURS
        if run.pto_leave_type_id:
            pto_days = sum(settlement.balance_hours(
                [emp.id], run.pto_leave_type_id.ids, target_date=today).values()) / DAILY_HOURS
        return _('Balance now: Annual %(a).2f d, Extra %(e).2f d, PTO %(p).2f d.') % {
            'a': annual, 'e': extra_days, 'p': pto_days,
        }

    def _audit_balance_snapshot(self):
        """Live Annual, Extra, and PTO balances at the audit end date."""
        self.ensure_one()
        run = self.run_id
        emp = self.employee_id.sudo()
        settlement = self.env['pfr.settlement'].sudo()
        end = run._employee_recon_end_date(emp, run.as_of_date) if emp and run else fields.Date.context_today(self)
        annual = extra = pto = 0.0
        if emp and run.leave_type_id:
            annual = settlement.balance_hours(
                [emp.id], run.leave_type_id.ids, target_date=end
            ).get((emp.id, run.leave_type_id.id), 0.0) / DAILY_HOURS
        types = settlement.leave_types(emp.company_id) if emp else {}
        if emp and types.get('extra'):
            extra = sum(settlement.balance_hours([emp.id], types['extra'].ids, target_date=end).values())
        if emp and types.get('pto'):
            pto = sum(settlement.balance_hours([emp.id], types['pto'].ids, target_date=end).values())
        return {
            'end': end,
            'annual_days': annual,
            'annual_hours': annual * DAILY_HOURS,
            'extra_hours': extra,
            'pto_hours': pto,
        }

    def _audit_adjustment_report_values(self):
        """Values printed on the HR balance-adjustment PDF."""
        self.ensure_one()
        snap = self._audit_balance_snapshot()
        prior = []
        if self.employee_id:
            allocs = self.env['hr.leave.allocation'].sudo().search([
                ('employee_id', '=', self.employee_id.id),
                ('state', '=', 'validate'),
                '|', '|', '|',
                ('name', 'ilike', 'correction'),
                ('name', 'ilike', 'Balance Sheet Audit'),
                ('name', 'ilike', 'replay to'),
                ('name', 'ilike', 'Public Holiday PTO'),
            ], order='id')
            for alloc in allocs:
                prior.append('%s | %s | %+.4f d | %s' % (
                    alloc.holiday_status_id.name or '',
                    fields.Date.to_string(alloc.date_from) if alloc.date_from else '',
                    alloc.number_of_days or 0.0,
                    alloc.name or '',
                ))
        months = []
        for month in self.month_line_ids.sorted(lambda m: (m.month_date or fields.Date.today(), m.id)):
            months.append({
                'label': month.month_date.strftime('%b %Y') if month.month_date else '',
                'slip': month.payslip_id.display_name if month.payslip_id else '',
                'lateness': month.gross_undertime or 0.0,
                'extra': month.should_covered_extra or 0.0,
                'pto': month.should_covered_pto or 0.0,
                'annual': month.should_covered_annual or 0.0,
                'cash_should': month.should_cash_hours or 0.0,
                'cash_actual': month.actual_cash_hours or 0.0,
                'refund': month.annual_refund_hours or 0.0,
                'note': month.note or '',
            })
        return {
            'arabic_name': self.arabic_name or '',
            'english_name': self.english_name or (self.employee_id.name if self.employee_id else self.excel_name or ''),
            'emp_number': self.emp_number or '',
            'sheet_name': self.excel_name or '',
            'run_name': self.run_id.name or '',
            'end': fields.Date.to_string(snap['end']) if snap.get('end') else '',
            'annual_days': snap['annual_days'],
            'annual_hours': snap['annual_hours'],
            'extra_hours': snap['extra_hours'],
            'pto_hours': snap['pto_hours'],
            'planned_annual': self.planned_annual_days or 0.0,
            'planned_extra': self.planned_extra_days or 0.0,
            'planned_pto': self.planned_pto_days or 0.0,
            'cash_hours': self.cash_diff_hours_total or 0.0,
            'already_fixed': self.fix_steps == 'prior_fix',
            'equations': self._audit_equations_text(),
            'prior': prior,
            'months': months,
            'report_date': fields.Date.to_string(fields.Date.context_today(self)),
        }

    def _audit_attach_adjustment_pdf(self):
        """Render the HR PDF and attach it on the audit line and the employee."""
        Report = self.env['ir.actions.report'].sudo()
        Attachment = self.env['ir.attachment'].sudo()
        for line in self:
            if not line.employee_id or line.audit_status != 'matched':
                continue
            try:
                pdf, _ctype = Report._render_qweb_pdf(
                    'leave_balance_recon.action_report_audit_adjustment', line.ids)
            except Exception:
                _logger.exception('[balance_sheet_audit] PDF failed for line %s', line.id)
                continue
            filename = 'Balance Adjustment - %s.pdf' % (
                line.english_name or line.employee_id.name or line.excel_name or line.id)
            line.write({
                'adjustment_pdf': base64.b64encode(pdf),
                'adjustment_pdf_filename': filename,
            })
            existing = Attachment.search([
                ('res_model', '=', 'hr.employee'),
                ('res_id', '=', line.employee_id.id),
                ('name', '=', filename),
            ])
            vals = {
                'name': filename,
                'type': 'binary',
                'datas': base64.b64encode(pdf),
                'res_model': 'hr.employee',
                'res_id': line.employee_id.id,
                'mimetype': 'application/pdf',
            }
            if existing:
                existing.write({'datas': vals['datas'], 'mimetype': 'application/pdf'})
            else:
                Attachment.create(vals)
        return True

    def _audit_log(self, text):
        self.ensure_one()
        now = fields.Datetime.now()
        stamp = fields.Datetime.context_timestamp(self, now).strftime('%Y-%m-%d %H:%M')
        entry = '[%s] %s: %s\n' % (stamp, self.env.user.name, text)
        self.write({'fix_log': (self.fix_log or '') + entry, 'fix_date': now})

# -*- coding: utf-8 -*-
"""Balance Sheet Audit: upload a balance sheet, compare with Odoo, apply the same fixes as before.

Reuses the Leave Balance Recon run/line pipeline (Excel parse, Annual/Extra/PTO diffs, Aug-Nov cash
replay). Adds: Not-in-Sheet lines, search fields, per-line Fix Log, and batched fixing (immediate for
small selections, background cron for large ones).
"""
from odoo import api, fields, models, _
from odoo.exceptions import UserError

from .leave_balance_recon import ALLOC_CTX, DAILY_HOURS, ZERO_EPS, _logger
from .leave_balance_recon_month import PH_RATE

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
        self._audit_add_not_in_sheet()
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
        # 1. Allocations linked to any previous recon/audit run
        prev_lines = self.env['leave.balance.recon.line'].sudo().search([
            ('employee_id', 'in', emp_ids),
            ('run_id', '!=', self.id),
            '|', '|',
            ('allocation_id', '!=', False),
            ('extra_allocation_id', '!=', False),
            ('pto_allocation_id', '!=', False),
        ])
        linked_alloc_ids = set(
            prev_lines.mapped('allocation_id').ids
            + prev_lines.mapped('extra_allocation_id').ids
            + prev_lines.mapped('pto_allocation_id').ids
        )
        # 2. Validated regular allocations whose name indicates a manual / shell / recon / audit fix
        name_domain = [
            ('employee_id', 'in', emp_ids),
            ('state', '=', 'validate'),
            ('allocation_type', '!=', 'accrual'),
            '|', '|', '|', '|', '|',
            ('name', 'ilike', 'Balance Sheet Audit'),
            ('name', 'ilike', 'Recon'),
            ('name', 'ilike', 'Cash'),
            ('name', 'ilike', 'Manual Fix'),
            ('name', 'ilike', 'Over-deduct'),
            ('id', 'in', list(linked_alloc_ids) or [0]),
        ]
        prior_allocs = Alloc.search(name_domain, order='id asc')
        by_emp = {}
        for a in prior_allocs:
            nm = (a.name or '').lower()
            if 'lateness settlement' in nm:
                continue
            by_emp.setdefault(a.employee_id.id, []).append(a)

        for line in matched:
            allocs = by_emp.get(line.employee_id.id)
            if not allocs:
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
            cash_h = max(line.cash_diff_hours_total or 0.0, 0.0)
            reason = ''
            if cash_h >= 0.01:
                reason = _(
                    ' Reason: Aug–Nov payslips had %.2f h (%.4f d) over-deducted cash; instead of editing '
                    'closed payslips, the difference was compensated via leave allocation.'
                ) % (cash_h, cash_h / DAILY_HOURS)
            msg = _(
                'ALREADY FIXED EARLIER — automatically marked as Applied and skipped to prevent double-fixing.\n'
                'Prior fix allocation(s) found:\n  - %(allocs)s%(reason)s\n%(bal)s'
            ) % {
                'allocs': '\n  - '.join(alloc_lines),
                'reason': reason,
                'bal': line._audit_balances_text(),
            }
            line.write({
                'fix_state': 'done',
                'state': 'done',
                'fix_steps': 'prior_fix',
            })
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
    planned_annual_days = fields.Float(
        string='Annual To Add (d)', compute='_compute_audit_plan', digits=(16, 4),
        help='Annual diff (days) + over-deducted cash hours converted to days (÷8).')
    planned_extra_days = fields.Float(
        string='Extra To Add (d)', compute='_compute_audit_plan', digits=(16, 4))
    planned_pto_days = fields.Float(
        string='PTO To Add (d)', compute='_compute_audit_plan', digits=(16, 4),
        help='Diff PTO hours (×1.5 scale) converted to real days.')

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

    @api.depends('diff_days', 'cash_diff_hours_total', 'diff_extra_hours', 'diff_pto_hours')
    def _compute_audit_plan(self):
        for line in self:
            cash_days = max(line.cash_diff_hours_total or 0.0, 0.0) / DAILY_HOURS
            line.planned_annual_days = round((line.diff_days or 0.0) + cash_days, 4)
            line.planned_extra_days = round((line.diff_extra_hours or 0.0) / DAILY_HOURS, 4)
            line.planned_pto_days = round((line.diff_pto_hours or 0.0) / PH_RATE / DAILY_HOURS, 4)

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
            plan.append(('annual', run.leave_type_id, self.planned_annual_days, _('Annual Leave')))
        if abs(self.planned_extra_days) >= ZERO_EPS and run.extra_leave_type_id and 'extra' not in steps:
            plan.append(('extra', run.extra_leave_type_id, self.planned_extra_days, _('Extra Hours')))
        if abs(self.planned_pto_days) >= ZERO_EPS and run.pto_leave_type_id and 'pto' not in steps:
            plan.append(('pto', run.pto_leave_type_id, self.planned_pto_days, _('Paid Time Off')))

        if not plan:
            if steps:
                self.fix_state = 'done'
                self._audit_log(_('Already applied earlier. Nothing new to add.'))
            else:
                self.fix_state = 'skipped'
                self._audit_log(_('No change needed. Odoo already matches the sheet.'))
            return True

        try:
            with self.env.cr.savepoint():
                created = []
                for key, ltype, days, label in plan:
                    alloc = self._audit_create_allocation(ltype, days, label)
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
                    'over-deducted cash %(hours).2f h (= %(cash).4f d). Allocation #%(id)s created.'
                ) % {
                    'days': days, 'diff': self.diff_days or 0.0,
                    'hours': max(self.cash_diff_hours_total or 0.0, 0.0),
                    'cash': max(self.cash_diff_hours_total or 0.0, 0.0) / DAILY_HOURS,
                    'id': alloc.id,
                })
            else:
                parts.append(_('%(label)s %(days)+.4f d. Allocation #%(id)s created.') % {
                    'label': label, 'days': days, 'id': alloc.id,
                })
        if (self.cash_diff_hours_total or 0.0) < -0.01:
            parts.append(_(
                'Note: cash was under-deducted by %.2f h in Aug-Nov. Not charged, no action taken.'
            ) % abs(self.cash_diff_hours_total))
        parts.append(self._audit_balances_text())
        self._audit_log(' '.join(parts))
        return True

    def _audit_create_allocation(self, leave_type, days, label):
        self.ensure_one()
        Alloc = self.env['hr.leave.allocation'].sudo()
        vals = {
            'name': _('Balance Sheet Audit %s (%s d)') % (label, round(days, 4)),
            'employee_id': self.employee_id.id,
            'holiday_status_id': leave_type.id,
            'number_of_days': round(days, 4),
            'date_from': self.run_id.as_of_date,
        }
        if 'holiday_type' in Alloc._fields:
            vals['holiday_type'] = 'employee'
        if 'allocation_type' in Alloc._fields:
            vals['allocation_type'] = 'regular'
        alloc = Alloc.with_context(**ALLOC_CTX).create(vals)
        self._validate_allocation(alloc)
        if alloc.state != 'validate':
            raise UserError(_('Allocation %s is not validated (state %s).') % (alloc.id, alloc.state))
        return alloc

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

    def _audit_log(self, text):
        self.ensure_one()
        now = fields.Datetime.now()
        stamp = fields.Datetime.context_timestamp(self, now).strftime('%Y-%m-%d %H:%M')
        entry = '[%s] %s: %s\n' % (stamp, self.env.user.name, text)
        self.write({'fix_log': (self.fix_log or '') + entry, 'fix_date': now})

# -*- coding: utf-8 -*-
import json

from odoo import api, fields, models, _
from odoo.exceptions import UserError

from .htor_constants import OT_RATE, PH_RATE, DAILY_HOURS, HOURLY_DIVISOR
from .htor_preview_snapshot import BALANCE_EPS, _read_live_odoo_balances


class HtorRun(models.Model):
    _name = 'htor.run'
    _description = 'Historical Time-Off Reconciliation Run'
    _order = 'id desc'
    _inherit = ['mail.thread', 'mail.activity.mixin']

    name = fields.Char(required=True, tracking=True, default=lambda self: _('New'))
    company_id = fields.Many2one(
        'res.company', required=True, tracking=True,
        default=lambda self: self.env.company)
    date_from = fields.Date(required=True, tracking=True)
    date_to = fields.Date(required=True, tracking=True)
    state = fields.Selection([
        ('draft', 'Draft'),
        ('imported', 'Imported'),
        ('validated', 'Validated'),
        ('calculated', 'Calculated'),
        ('reviewed', 'Reviewed'),
        ('approved', 'Approved'),
        ('applied', 'Applied'),
        ('rolled_back', 'Rolled Back'),
    ], default='draft', required=True, tracking=True, copy=False)

    settings_snapshot = fields.Text(
        string='Settings Snapshot', copy=False, readonly=True,
        help='Immutable JSON of rates and priority used for this run.')
    excel_attachment_id = fields.Many2one('ir.attachment', string='Source Excel', copy=False)
    calculation_version = fields.Integer(default=0, copy=False)
    calculated_at = fields.Datetime(readonly=True, copy=False)
    calculated_by = fields.Many2one('res.users', readonly=True, copy=False)
    approved_at = fields.Datetime(readonly=True, copy=False)
    approved_by = fields.Many2one('res.users', readonly=True, copy=False)
    applied_at = fields.Datetime(readonly=True, copy=False)
    applied_by = fields.Many2one('res.users', readonly=True, copy=False)

    preview_snapshot_id = fields.Many2one(
        'htor.preview.snapshot', string='Approved Preview Snapshot',
        copy=False, readonly=True,
        help='Immutable Odoo balances + proposed corrections frozen at Approve.')
    approved_calculation_version = fields.Integer(
        related='preview_snapshot_id.calculation_version', readonly=True)
    preview_snapshot_line_count = fields.Integer(
        related='preview_snapshot_id.line_count', readonly=True)
    preview_snapshot_ids = fields.One2many(
        'htor.preview.snapshot', 'run_id', string='Preview Snapshots', readonly=True)
    approval_scope_display = fields.Char(
        string='Approval Scope', compute='_compute_approval_scope_display')

    import_line_ids = fields.One2many('htor.import.line', 'run_id', string='Import Lines')
    employee_ids = fields.One2many('htor.employee', 'run_id', string='Employees')
    exception_ids = fields.One2many('htor.exception', 'run_id', string='Exceptions')
    allocation_ids = fields.One2many('htor.allocation', 'run_id', string='Corrective Allocations')

    employee_count = fields.Integer(compute='_compute_stats')
    exception_count = fields.Integer(compute='_compute_stats')
    review_pending_count = fields.Integer(compute='_compute_stats')
    positive_corr_count = fields.Integer(compute='_compute_stats')
    negative_corr_count = fields.Integer(compute='_compute_stats')
    note = fields.Text()

    @api.depends('employee_ids', 'employee_ids.corr_extra_h', 'employee_ids.corr_pto_h',
                 'employee_ids.corr_annual_d', 'exception_ids',
                 'exception_ids.requires_review', 'exception_ids.resolved')
    def _compute_stats(self):
        for run in self:
            emps = run.employee_ids
            run.employee_count = len(emps)
            run.exception_count = len(run.exception_ids)
            run.review_pending_count = len(run.exception_ids.filtered(
                lambda e: e.requires_review and not e.resolved))
            pos = neg = 0
            for e in emps:
                total = (e.corr_extra_h or 0.0) + (e.corr_pto_h or 0.0) + (e.corr_annual_d or 0.0) * DAILY_HOURS
                if total > 0.01:
                    pos += 1
                elif total < -0.01:
                    neg += 1
            run.positive_corr_count = pos
            run.negative_corr_count = neg

    @api.depends(
        'preview_snapshot_id', 'preview_snapshot_id.calculation_version',
        'preview_snapshot_id.line_count', 'preview_snapshot_id.approved_at',
        'preview_snapshot_id.state', 'calculation_version', 'state')
    def _compute_approval_scope_display(self):
        for run in self:
            snap = run.preview_snapshot_id
            if not snap:
                run.approval_scope_display = _('No approved Preview snapshot')
                continue
            run.approval_scope_display = _(
                'Snapshot %(sid)s | calc v%(ver)s | %(n)s employees | %(st)s | approved %(at)s',
                sid=snap.id,
                ver=snap.calculation_version,
                n=snap.line_count,
                st=snap.state,
                at=snap.approved_at or '',
            )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code('htor.run') or _('HTOR')
            vals['settings_snapshot'] = json.dumps(self._default_settings_snapshot(), sort_keys=True)
        return super().create(vals_list)

    @api.model
    def _default_settings_snapshot(self):
        return {
            'ot_rate': OT_RATE,
            'ph_rate': PH_RATE,
            'daily_hours': DAILY_HOURS,
            'hourly_divisor': HOURLY_DIVISOR,
            'annual_consume_order': 'regular_then_accrual',
            'settlement_priority': ['extra', 'pto', 'annual', 'cash'],
            'compensation': 'fold_into_closing_once',
            'actual_odoo': 'full_dashboard',
            'payslip_writes': False,
            'extra_pto_units': 'weighted_hours',
            'annual_units': 'days',
            'apply_remultiply': False,
        }

    def action_reset_draft(self):
        for run in self:
            if run.state == 'applied':
                raise UserError(_('Rollback allocations before resetting an applied run.'))
            run._htor_supersede_preview_snapshots(_('Run reset to draft'))
            run.write({
                'state': 'draft',
                'preview_snapshot_id': False,
                'approved_at': False,
                'approved_by': False,
            })

    def action_mark_imported(self):
        """Prefer action_import_excel (parses the file). Kept for workflow compatibility."""
        self.write({'state': 'imported'})

    def action_mark_reviewed(self):
        self.filtered(lambda r: r.state == 'calculated').write({'state': 'reviewed'})

    def _htor_pending_review_exceptions(self):
        self.ensure_one()
        return self.exception_ids.filtered(
            lambda e: e.requires_review and not e.resolved)

    def _htor_assert_no_pending_reviews(self, action_label):
        """Block Approve/Apply while any required review (incl. PTO/Annual) is open."""
        self.ensure_one()
        pending = self._htor_pending_review_exceptions()
        if not pending:
            return
        by_code = {}
        for exc in pending:
            by_code.setdefault(exc.code or '?', []).append(exc)
        parts = [
            _('%(code)s: %(n)s', code=code, n=len(recs))
            for code, recs in sorted(by_code.items())
        ]
        raise UserError(_(
            '%(action)s blocked: %(n)s unresolved review exception(s) remain '
            '(%(parts)s). Resolve every case in Exception Review Queue — '
            'including PTO rest-OT and Annual balance reviews. '
            'Ordinary approval cannot bypass these cases.',
            action=action_label, n=len(pending), parts=', '.join(parts),
        ))

    def _htor_invalidate_preview_for_review(self, reason=''):
        """Invalidate approved Preview after a review decision affecting calc inputs.

        Does not modify correction amounts, allocations, payslips, or balances.
        """
        self.ensure_one()
        self._htor_supersede_preview_snapshots(reason or _('Superseded by review decision'))
        vals = {
            'preview_snapshot_id': False,
            'approved_at': False,
            'approved_by': False,
        }
        if self.state == 'approved':
            vals['state'] = 'calculated'
        self.write(vals)

    def action_approve(self):
        for run in self:
            if run.state not in ('reviewed', 'calculated'):
                raise UserError(_('Run must be calculated/reviewed before approval.'))
            if not run.calculation_version:
                raise UserError(_('Calculate the run before approval (calculation version is 0).'))
            blocking = run.exception_ids.filtered('blocking')
            if blocking:
                raise UserError(_('Resolve blocking exceptions before approval.'))
            run._htor_assert_no_pending_reviews(_('Approve'))
            run._htor_assert_no_pending_termination_settlements(_('Approve'))
            snap = run._htor_freeze_preview_snapshot()
            run.write({
                'state': 'approved',
                'approved_at': fields.Datetime.now(),
                'approved_by': self.env.uid,
                'preview_snapshot_id': snap.id,
            })

    def _htor_supersede_preview_snapshots(self, reason=''):
        self.ensure_one()
        active = self.preview_snapshot_ids.filtered(lambda s: s.state == 'active')
        if active:
            active.write({'state': 'superseded', 'note': (active[:1].note or '') + ('\n' + reason if reason else '')})

    def _htor_freeze_preview_snapshot(self):
        """Create immutable snapshot of Odoo balances + proposed corrections."""
        self.ensure_one()
        self._htor_supersede_preview_snapshots(_('Superseded by new approval'))
        now = fields.Datetime.now()
        pending = self.exception_ids.filtered(
            lambda e: e.requires_review and not e.resolved)
        blocking = self.exception_ids.filtered('blocking')
        source = {
            'run_id': self.id,
            'run_name': self.name,
            'calculation_version': self.calculation_version,
            'calculated_at': str(self.calculated_at or ''),
            'calculated_by': self.calculated_by.id if self.calculated_by else False,
            'excel_attachment_id': self.excel_attachment_id.id if self.excel_attachment_id else False,
            'excel_attachment_name': self.excel_attachment_id.name if self.excel_attachment_id else False,
            'settings_snapshot': self.settings_snapshot,
            'employee_line_ids': self.employee_ids.ids,
            'employee_line_count': len(self.employee_ids),
            'frozen_at': str(now),
            'frozen_by': self.env.uid,
            'approval_status': {
                'run_state_at_freeze': self.state,
                'pending_review_count': len(pending),
                'blocking_count': len(blocking),
            },
            'exceptions': {
                'pending_review_count': len(pending),
                'blocking_count': len(blocking),
                'pending_review': [{
                    'id': e.id,
                    'code': e.code,
                    'employee_id': e.employee_id.id if e.employee_id else False,
                    'employee_name': e.employee_id.name if e.employee_id else False,
                    'blocking': bool(e.blocking),
                    'requires_review': True,
                    'resolved': False,
                } for e in pending],
            },
            'pending_review': len(pending),
            'units': {
                'extra': 'weighted_hours',
                'pto': 'weighted_hours',
                'annual': 'days',
                'remultiply_at_apply': False,
            },
        }
        snap = self.env['htor.preview.snapshot'].create({
            'run_id': self.id,
            'name': _('%(run)s Preview v%(ver)s', run=self.name, ver=self.calculation_version),
            'state': 'active',
            'calculation_version': self.calculation_version,
            'settings_snapshot': self.settings_snapshot,
            'calculated_at': self.calculated_at,
            'calculated_by': self.calculated_by.id if self.calculated_by else False,
            'approved_at': now,
            'approved_by': self.env.uid,
            'source_identifiers': json.dumps(source, sort_keys=True),
            'note': _(
                'Frozen at Approve. Apply must use these Odoo balances and '
                'correction amounts; Extra/PTO already weighted hours; Annual days. '
                'Unresolved review: %(pending)s; blocking: %(blocking)s.',
                pending=len(pending), blocking=len(blocking),
            ),
        })
        Line = self.env['htor.preview.snapshot.line']
        vals_list = []
        for line in self.employee_ids:
            # Account for every matched employee line (incl. zero corr / block_apply).
            # transfer/unmatched stay out of the correction pack.
            if line.category in ('transfer', 'unmatched'):
                continue
            if not line.employee_id:
                continue
            vals_list.append({
                'snapshot_id': snap.id,
                'employee_line_id': line.id,
                'employee_id': line.employee_id.id,
                'employee_name': line.employee_id.name,
                'hire_date': line.hire_date,
                'termination_date': line.termination_date,
                'recon_extra_h': line.recon_extra_h,
                'recon_pto_h': line.recon_pto_h,
                'recon_annual_regular_d': line.recon_annual_regular_d,
                'recon_annual_accrual_d': line.recon_annual_accrual_d,
                'recon_annual_d': line.recon_annual_d,
                'odoo_extra_h': line.odoo_extra_h,
                'odoo_pto_h': line.odoo_pto_h,
                'odoo_annual_d': line.odoo_annual_d,
                'corr_extra_h': line.corr_extra_h,
                'corr_pto_h': line.corr_pto_h,
                'corr_annual_d': line.corr_annual_d,
            })
        if vals_list:
            Line.create(vals_list)
        return snap

    def _htor_validate_preview_snapshot_for_apply(self):
        """Block Apply if live Odoo balances or calc version differ from approved snapshot.

        Never recalculates correction amounts. Returns the active snapshot.
        """
        self.ensure_one()
        snap = self.preview_snapshot_id
        if not snap or snap.state != 'active':
            raise UserError(_(
                'No active approved Preview snapshot. Approve the current Preview '
                'again before Apply.'
            ))
        if snap.calculation_version != self.calculation_version:
            raise UserError(_(
                'Approved calculation version %(aprov)s is no longer current '
                '(run is v%(cur)s). Recalculate, re-review, and approve again '
                'before Apply. Correction amounts will not be silently recalculated.',
                aprov=snap.calculation_version, cur=self.calculation_version,
            ))
        drifts = []
        for sline in snap.line_ids:
            line = sline.employee_line_id
            if not line or not line.employee_id:
                continue
            live_e, live_p, live_a = _read_live_odoo_balances(line)
            checks = [
                ('Extra', sline.odoo_extra_h, live_e, 'h'),
                ('PTO', sline.odoo_pto_h, live_p, 'h'),
                ('Annual', sline.odoo_annual_d, live_a, 'd'),
            ]
            for label, approved, live, unit in checks:
                diff = round(float(live or 0.0) - float(approved or 0.0), 6)
                if abs(diff) > BALANCE_EPS:
                    drifts.append(_(
                        '%(emp)s | %(type)s | approved=%(ap)s %(u)s | current=%(cu)s %(u)s | diff=%(d)s %(u)s',
                        emp=sline.employee_name or line.employee_id.name,
                        type=label,
                        ap=round(float(approved or 0.0), 4),
                        cu=round(float(live or 0.0), 4),
                        d=round(diff, 4),
                        u=unit,
                    ))
        if drifts:
            detail = '\n'.join(drifts[:40])
            more = _('… and %(n)s more', n=len(drifts) - 40) if len(drifts) > 40 else ''
            raise UserError(_(
                'Apply blocked: Odoo balances changed since approved Preview '
                'snapshot (calc v%(ver)s). Re-run Preview, review impact, and '
                'approve again. Corrections are never silently recalculated.\n\n%(d)s\n%(m)s',
                ver=snap.calculation_version,
                d=detail,
                m=more,
            ))
        return snap

    def action_open_review_queue(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Exception Review Queue'),
            'res_model': 'htor.exception',
            'view_mode': 'list,form',
            'domain': [
                ('run_id', '=', self.id),
                ('requires_review', '=', True),
            ],
            'context': {
                'search_default_unresolved': 1,
                'default_run_id': self.id,
            },
        }

    def action_open_pending_term_settlements(self):
        self.ensure_one()
        self._htor_sync_pending_termination_exceptions()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Pending Termination Settlements'),
            'res_model': 'htor.exception',
            'view_mode': 'list,form',
            'domain': [
                ('run_id', '=', self.id),
                ('code', '=', 'pending_termination_settlement'),
                ('resolved', '=', False),
            ],
            'context': {'default_run_id': self.id},
        }

    def action_open_preview_snapshot(self):
        self.ensure_one()
        if not self.preview_snapshot_id:
            raise UserError(_('No approved Preview snapshot on this run.'))
        return self.preview_snapshot_id.action_open_lines()

    def action_calculate(self):
        """Recalculate all employees. Payslips are never written."""
        self.ensure_one()
        if self.state in ('approved', 'applied'):
            raise UserError(_(
                'Cannot recalculate an approved/applied run. Reset (or rollback) first. '
                'A new Preview approval is required before Apply.'
            ))
        if self.state not in ('validated', 'calculated', 'reviewed'):
            raise UserError(_('Validate the import before calculating.'))
        self._htor_supersede_preview_snapshots(_('Superseded by recalculation'))
        self.employee_ids._htor_calculate()
        self.write({
            'state': 'calculated',
            'calculation_version': self.calculation_version + 1,
            'calculated_at': fields.Datetime.now(),
            'calculated_by': self.env.uid,
            'settings_snapshot': json.dumps(self._default_settings_snapshot(), sort_keys=True),
            'preview_snapshot_id': False,
            'approved_at': False,
            'approved_by': False,
        })
        # Surface Draft/Verify termination settlements in Exception Review (blocking).
        self._htor_sync_pending_termination_exceptions()
        return True

    def action_apply_corrections(self):
        self.ensure_one()
        if self.state != 'approved':
            raise UserError(_('Only approved runs can apply corrections.'))
        if self.allocation_ids.filtered(lambda a: a.state == 'applied'):
            raise UserError(_(
                'Corrections already applied for this run. Duplicate Apply is blocked.'
            ))
        # Even with an approved snapshot, unresolved reviews still block Apply.
        self._htor_assert_no_pending_reviews(_('Apply'))
        # Draft/Verify termination slips that will mutate Time Off on Validate —
        # Apply is atomic for the run; block the entire run (never projected Apply).
        self._htor_assert_no_pending_termination_settlements(_('Apply'))
        snap = self._htor_validate_preview_snapshot_for_apply()
        # Apply frozen snapshot corrections only — never live-recomputed deltas
        self.employee_ids._htor_apply_corrections(preview_snapshot=snap)
        snap.write({'state': 'applied'})
        self.write({
            'state': 'applied',
            'applied_at': fields.Datetime.now(),
            'applied_by': self.env.uid,
        })
        return True

    def action_register_balance_review_cases(self, pto_cases=None, annual_cases=None):
        """Create/ensure pending PTO rest-OT and Annual drift review exceptions.

        Idempotent per (run, employee, code). Does not Approve/Apply or change balances.
        pto_cases / annual_cases: list of dict evidence payloads.
        """
        self.ensure_one()
        Exception = self.env['htor.exception']
        created = Exception.browse()
        emp_map = {
            line.employee_id.id: line
            for line in self.employee_ids if line.employee_id
        }

        for case in (pto_cases or []):
            emp_id = int(case['employee_id'])
            line = emp_map.get(emp_id)
            if not line:
                raise UserError(_(
                    'Cannot register PTO review: employee %(id)s not on run %(run)s.',
                    id=emp_id, run=self.name,
                ))
            existing = self.exception_ids.filtered(
                lambda e, lid=line.id: e.code == 'pto_rest_ot_discrepancy'
                and e.employee_line_id.id == lid
                and not e.resolved
            )
            if existing:
                continue
            months = case.get('months') or []
            # Primary affected month = first month with non-zero delta
            primary = next(
                (m for m in months if abs(float(m.get('delta_h') or 0.0)) > 1e-9),
                months[0] if months else {},
            )
            period = primary.get('period') or []
            period_str = (
                '%s → %s' % (period[0], period[1]) if len(period) == 2
                else (case.get('affected_period') or '')
            )
            prev_h = float(primary.get('old_earned_pto_h', case.get('previous_value', 0.0)) or 0.0)
            curr_h = float(primary.get('new_earned_pto_h', case.get('current_value', 0.0)) or 0.0)
            diff_h = float(primary.get('delta_h', curr_h - prev_h) or 0.0)
            evidence = {
                'employee_id': emp_id,
                'employee_name': case.get('employee_name') or line.employee_id.name,
                'reason': 'Rest-day overtime / PTO source-data discrepancy between calculation versions.',
                'total_delta_h': case.get('total_delta_h'),
                'old_months': case.get('old_months'),
                'new_months': case.get('new_months'),
                'months': months,
                'status': 'PENDING_HR_CONFIRMATION',
                'do_not_auto_accept': True,
            }
            created |= Exception.create({
                'run_id': self.id,
                'employee_line_id': line.id,
                'code': 'pto_rest_ot_discrepancy',
                'name': _(
                    'PTO rest-OT discrepancy for %(emp)s (id %(id)s): '
                    'period %(period)s | previous %(prev)s h → current %(curr)s h '
                    '(diff %(diff)s h). Confirm source attendance before Approve.',
                    emp=line.employee_id.name, id=emp_id, period=period_str,
                    prev=round(prev_h, 4), curr=round(curr_h, 4), diff=round(diff_h, 4),
                ),
                'blocking': False,
                'requires_review': True,
                'resolved': False,
                'review_status': 'pending',
                'affected_period': period_str,
                'previous_value': '%.4f h' % prev_h,
                'current_value': '%.4f h' % curr_h,
                'difference_value': '%+.4f h' % diff_h,
                'evidence_json': json.dumps(evidence, sort_keys=True, default=str),
            })

        for case in (annual_cases or []):
            emp_id = int(case['employee_id'])
            line = emp_map.get(emp_id)
            if not line:
                raise UserError(_(
                    'Cannot register Annual review: employee %(id)s not on run %(run)s.',
                    id=emp_id, run=self.name,
                ))
            existing = self.exception_ids.filtered(
                lambda e, lid=line.id: e.code == 'odoo_annual_balance_drift'
                and e.employee_line_id.id == lid
                and not e.resolved
            )
            if existing:
                continue
            prev_d = float(case.get('previous_odoo_annual_d', case.get('odoo_v1', 0.0)) or 0.0)
            curr_d = float(case.get('current_odoo_annual_d', case.get('odoo_v2', 0.0)) or 0.0)
            diff_d = float(case.get('difference_d', curr_d - prev_d) or 0.0)
            evidence = {
                'employee_id': emp_id,
                'employee_name': case.get('employee_name') or line.employee_id.name,
                'previous_odoo_annual_d': prev_d,
                'current_odoo_annual_d': curr_d,
                'difference_d': diff_d,
                'status': 'PENDING_HISTORICAL_BALANCE_CONFIRMATION',
                'do_not_auto_accept': True,
            }
            created |= Exception.create({
                'run_id': self.id,
                'employee_line_id': line.id,
                'code': 'odoo_annual_balance_drift',
                'name': _(
                    'Odoo Annual balance drift for %(emp)s (id %(id)s): '
                    'previous %(prev)s d → current %(curr)s d (diff %(diff)s d). '
                    'Confirm historical balance basis before Approve.',
                    emp=line.employee_id.name, id=emp_id,
                    prev=round(prev_d, 4), curr=round(curr_d, 4), diff=round(diff_d, 4),
                ),
                'blocking': False,
                'requires_review': True,
                'resolved': False,
                'review_status': 'pending',
                'affected_period': case.get('affected_period') or 'v1→v2 Preview Odoo Annual',
                'previous_value': '%.4f d' % prev_d,
                'current_value': '%.4f d' % curr_d,
                'difference_value': '%+.4f d' % diff_d,
                'evidence_json': json.dumps(evidence, sort_keys=True, default=str),
            })
        return created

    def action_rollback(self):
        self.ensure_one()
        if self.state != 'applied':
            raise UserError(_('Only applied runs can be rolled back.'))
        self.allocation_ids._htor_rollback()
        self.write({'state': 'rolled_back'})
        return True

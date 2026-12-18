# -*- coding: utf-8 -*-
"""Detect draft/verify termination payslips that will mutate Time Off on Validate.

Used to block HTOR Apply (entire run) until those slips are validated and Preview
is refreshed. Never writes payslips, allocations, or employee balances itself.
"""
from __future__ import annotations

import json

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .htor_constants import DAILY_HOURS
from .htor_preview_snapshot import BALANCE_EPS, _read_live_odoo_balances

PENDING_TERM_CODE = 'pending_termination_settlement'
PENDING_HOURS_EPS = 0.01


class HtorRun(models.Model):
    _inherit = 'htor.run'

    pending_term_settlement_count = fields.Integer(
        compute='_compute_pending_term_settlement_count',
        string='Pending Term Settlements',
    )

    @api.depends('exception_ids', 'exception_ids.code', 'exception_ids.resolved')
    def _compute_pending_term_settlement_count(self):
        for run in self:
            run.pending_term_settlement_count = len(run.exception_ids.filtered(
                lambda e: e.code == PENDING_TERM_CODE and not e.resolved
            ))

    def _htor_is_termination_slip(self, slip):
        """True if slip is a termination clearance (PFR helper or structure name)."""
        if not slip:
            return False
        if hasattr(slip, '_pfr_is_termination'):
            try:
                return bool(slip._pfr_is_termination())
            except Exception:
                pass
        name = (slip.struct_id.name or '').lower() if slip.struct_id else ''
        return bool(
            getattr(slip, 'termination_clearance', False)
            or 'termination' in name
            or 'تيرمنيشن' in name
            or 'مخالصة' in name
        )

    def _htor_collect_pending_termination_settlements(self):
        """Return list of pending draft/verify termination settlement payloads.

        A slip is pending when Validate would change Time Off:
        - Annual Step 3 hours > eps, and/or
        - Extra remaining_* differs from live Extra, and/or
        - PTO remaining_* differs from live PTO.
        """
        self.ensure_one()
        Payslip = self.env['hr.payslip'].sudo()
        results = []
        for line in self.employee_ids:
            emp = line.employee_id
            if not emp:
                continue
            domain = [
                ('employee_id', '=', emp.id),
                ('state', 'in', ('draft', 'verify')),
                ('date_to', '>=', self.date_from),
                ('date_from', '<=', self.date_to),
            ]
            slips = Payslip.search(domain, order='date_to desc, id desc')
            term_slips = slips.filtered(lambda s: self._htor_is_termination_slip(s))
            if not term_slips:
                continue
            for slip in term_slips:
                live_e, live_p, live_a = _read_live_odoo_balances(line)
                cov_a_h = float(slip.lateness_covered_by_annual_leave or 0.0)
                rem_e = float(slip.remaining_extra_hours_balance or 0.0)
                rem_p = float(slip.remaining_pto_balance or 0.0)
                annual_pending = cov_a_h > PENDING_HOURS_EPS
                extra_pending = abs(rem_e - float(live_e or 0.0)) > PENDING_HOURS_EPS
                pto_pending = abs(rem_p - float(live_p or 0.0)) > PENDING_HOURS_EPS
                if not (annual_pending or extra_pending or pto_pending):
                    continue
                banks = []
                if annual_pending:
                    banks.append('Annual')
                if extra_pending:
                    banks.append('Extra')
                if pto_pending:
                    banks.append('PTO')
                results.append({
                    'employee_line_id': line.id,
                    'employee_id': emp.id,
                    'employee_name': emp.name,
                    'employee_number': emp.barcode or getattr(emp, 'employee_number', '') or '',
                    'payslip_id': slip.id,
                    'payslip_name': slip.name or '',
                    'payslip_number': getattr(slip, 'number', None) or slip.name or '',
                    'payslip_state': slip.state,
                    'date_from': str(slip.date_from or ''),
                    'date_to': str(slip.date_to or ''),
                    'is_termination': True,
                    'pending_annual_hours': round(cov_a_h, 4),
                    'pending_annual_days': round(cov_a_h / DAILY_HOURS, 4),
                    'target_extra_hours': round(rem_e, 4),
                    'live_extra_hours': round(float(live_e or 0.0), 4),
                    'target_pto_hours': round(rem_p, 4),
                    'live_pto_hours': round(float(live_p or 0.0), 4),
                    'live_annual_days': round(float(live_a or 0.0), 4),
                    'banks_affected': banks,
                    'annual_pending': annual_pending,
                    'extra_pending': extra_pending,
                    'pto_pending': pto_pending,
                })
        return results

    def _htor_sync_pending_termination_exceptions(self):
        """Create/update/auto-resolve pending_termination_settlement exceptions (UI + gates)."""
        Exception = self.env['htor.exception'].sudo()
        for run in self:
            pending = run._htor_collect_pending_termination_settlements()
            by_line_slip = {
                (p['employee_line_id'], p['payslip_id']): p for p in pending
            }
            existing = run.exception_ids.filtered(lambda e: e.code == PENDING_TERM_CODE)
            seen = set()
            for key, payload in by_line_slip.items():
                line_id, slip_id = key
                seen.add(key)
                match = existing.filtered(
                    lambda e, lid=line_id, sid=slip_id: (
                        e.employee_line_id.id == lid
                        and (json.loads(e.evidence_json or '{}').get('payslip_id') == sid)
                    )
                )[:1]
                name = _(
                    'Pending termination settlement: %(emp)s — payslip %(slip)s (%(state)s) '
                    '%(d1)s→%(d2)s. Banks on Validate: %(banks)s. '
                    'Validate the payslip, then Calculate and approve a new Preview before Apply.',
                    emp=payload['employee_name'],
                    slip=payload['payslip_id'],
                    state=payload['payslip_state'],
                    d1=payload['date_from'],
                    d2=payload['date_to'],
                    banks=', '.join(payload['banks_affected']) or '—',
                )
                vals = {
                    'run_id': run.id,
                    'employee_line_id': line_id,
                    'code': PENDING_TERM_CODE,
                    'name': name,
                    'blocking': True,
                    'requires_review': True,
                    'resolved': False,
                    'review_status': 'pending',
                    'affected_period': '%s → %s' % (payload['date_from'], payload['date_to']),
                    'previous_value': _(
                        'Live Annual %(a)s d | Extra %(e)s h | PTO %(p)s h',
                        a=payload['live_annual_days'],
                        e=payload['live_extra_hours'],
                        p=payload['live_pto_hours'],
                    ),
                    'current_value': _(
                        'Pending Annual %(ah)s h (%(ad)s d) | target Extra %(te)s h | target PTO %(tp)s h',
                        ah=payload['pending_annual_hours'],
                        ad=payload['pending_annual_days'],
                        te=payload['target_extra_hours'],
                        tp=payload['target_pto_hours'],
                    ),
                    'difference_value': ', '.join(payload['banks_affected']),
                    'evidence_json': json.dumps(payload, sort_keys=True, default=str),
                }
                if match:
                    upd = {k: vals[k] for k in (
                        'name', 'blocking', 'requires_review', 'affected_period',
                        'previous_value', 'current_value', 'difference_value', 'evidence_json',
                    )}
                    if match.resolved:
                        upd.update({
                            'resolved': False,
                            'resolved_by': False,
                            'resolved_at': False,
                            'review_status': 'pending',
                        })
                    match.write(upd)
                else:
                    Exception.create(vals)

            # Auto-resolve exceptions whose slip is no longer pending
            for exc in existing:
                if exc.resolved:
                    continue
                ev = {}
                try:
                    ev = json.loads(exc.evidence_json or '{}')
                except Exception:
                    ev = {}
                key = (exc.employee_line_id.id, ev.get('payslip_id'))
                if key not in seen:
                    exc.with_context(htor_review_decision=True).write({
                        'resolved': True,
                        'resolved_by': self.env.uid,
                        'resolved_at': fields.Datetime.now(),
                        'review_status': 'resolved_other',
                        'review_decision_reason': _(
                            'Auto-resolved: termination payslip no longer has pending '
                            'Draft/Verify settlement effects.'
                        ),
                    })
        return True

    def _htor_assert_no_pending_termination_settlements(self, action_label):
        """Block Approve/Apply for the whole run when any pending term settlement exists.

        Apply is atomic for the run (state → applied), so we never skip only some
        employees while marking the run applied.
        """
        self.ensure_one()
        self._htor_sync_pending_termination_exceptions()
        pending = self._htor_collect_pending_termination_settlements()
        if not pending:
            return
        lines = []
        for p in pending[:25]:
            lines.append(_(
                '• %(emp)s (id %(eid)s) | slip %(sid)s %(state)s %(d1)s→%(d2)s | '
                'Annual pending %(ah)s h | Extra target %(te)s h (live %(le)s) | '
                'PTO target %(tp)s h (live %(lp)s) | banks: %(banks)s',
                emp=p['employee_name'],
                eid=p['employee_id'],
                sid=p['payslip_id'],
                state=p['payslip_state'],
                d1=p['date_from'],
                d2=p['date_to'],
                ah=p['pending_annual_hours'],
                te=p['target_extra_hours'],
                le=p['live_extra_hours'],
                tp=p['target_pto_hours'],
                lp=p['live_pto_hours'],
                banks=', '.join(p['banks_affected']),
            ))
        more = _('… and %(n)s more', n=len(pending) - 25) if len(pending) > 25 else ''
        raise UserError(_(
            '%(action)s blocked for the entire run: %(n)s employee(s) have Draft/Verify '
            'termination payslip(s) that will change Time Off on Validate (Annual Step 3 '
            'and/or Extra/PTO force). Applying HTOR corrections now would double-cut or '
            'fight those settlements.\n\n'
            'Validate those payslips, then Calculate and approve a new Preview before Apply.\n\n'
            '%(detail)s\n%(more)s',
            action=action_label,
            n=len(pending),
            detail='\n'.join(lines),
            more=more,
        ))

    def _htor_invalidate_runs_for_employee_term_settlement(self, employee, reason=''):
        """Invalidate Preview on open HTOR runs that include this employee."""
        if not employee:
            return
        runs = self.sudo().search([
            ('state', 'in', ('calculated', 'reviewed', 'approved')),
            ('employee_ids.employee_id', '=', employee.id),
        ])
        for run in runs:
            run._htor_invalidate_preview_for_review(
                reason or _(
                    'Termination payslip settlement synced for %(emp)s — '
                    'recalculate and approve a new Preview before Apply.',
                    emp=employee.display_name,
                )
            )
            run._htor_sync_pending_termination_exceptions()


class HrPayslip(models.Model):
    _inherit = 'hr.payslip'

    def action_payslip_done(self):
        """After Time Off sync, invalidate HTOR Preview for affected employees."""
        term_emps = self.env['hr.employee']
        for slip in self:
            run_model = self.env['htor.run']
            if run_model._htor_is_termination_slip(slip) and slip.employee_id:
                term_emps |= slip.employee_id
        res = super().action_payslip_done()
        # _pfr_sync_settlements already ran in payroll_fix_recon's action_payslip_done
        for emp in term_emps:
            self.env['htor.run']._htor_invalidate_runs_for_employee_term_settlement(
                emp,
                _('Termination payslip validated for %(emp)s — Time Off updated; '
                  'HTOR Preview invalidated.',
                  emp=emp.display_name),
            )
        return res

    def action_payslip_draft(self):
        term_emps = self.env['hr.employee']
        for slip in self:
            if self.env['htor.run']._htor_is_termination_slip(slip) and slip.employee_id:
                term_emps |= slip.employee_id
        res = super().action_payslip_draft()
        for emp in term_emps:
            self.env['htor.run']._htor_invalidate_runs_for_employee_term_settlement(
                emp,
                _('Termination payslip returned to draft for %(emp)s — '
                  'recalculate HTOR Preview before Apply.',
                  emp=emp.display_name),
            )
        return res

    def compute_sheet(self):
        """If a draft termination slip is recomputed after HTOR Preview, invalidate."""
        res = super().compute_sheet()
        term_emps = self.env['hr.employee']
        for slip in self.filtered(lambda s: s.state in ('draft', 'verify')):
            if self.env['htor.run']._htor_is_termination_slip(slip) and slip.employee_id:
                # Only invalidate if an approved Preview exists on a run including this emp
                runs = self.env['htor.run'].sudo().search([
                    ('state', '=', 'approved'),
                    ('preview_snapshot_id', '!=', False),
                    ('employee_ids.employee_id', '=', slip.employee_id.id),
                ])
                if runs:
                    term_emps |= slip.employee_id
        for emp in term_emps:
            self.env['htor.run']._htor_invalidate_runs_for_employee_term_settlement(
                emp,
                _('Termination payslip recomputed for %(emp)s after Preview — '
                  'approve a new Preview before Apply.',
                  emp=emp.display_name),
            )
        return res

# -*- coding: utf-8 -*-
"""PTO/Annual balance review registration, Approve/Apply gates, audit trail."""
from unittest.mock import patch

from odoo.exceptions import UserError
from odoo.tests.common import TransactionCase

from odoo.addons.historical_timeoff_recon.models import htor_run as htor_run_mod


class TestHtorBalanceReviewGates(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        LeaveType = cls.env['hr.leave.type']

        def _ensure_lt(name):
            existing = LeaveType.search([
                ('name', '=', name),
                '|', ('company_id', '=', False), ('company_id', '=', cls.company.id),
            ], limit=1)
            if existing:
                return existing
            return LeaveType.create({
                'name': name,
                'requires_allocation': 'yes',
                'employee_requests': 'yes',
                'leave_validation_type': 'no_validation',
                'allocation_validation_type': 'no_validation',
                'company_id': cls.company.id,
            })

        cls.lt_extra = _ensure_lt('Extra Hours')
        cls.lt_pto = _ensure_lt('Paid Time Off')
        cls.lt_annual = _ensure_lt('Annual Leave')
        if 'fap_annual_leave_type_id' in cls.company._fields:
            cls.company.fap_annual_leave_type_id = cls.lt_annual.id

    def _make_run(self, **extra):
        vals = {
            'date_from': '2026-08-01',
            'date_to': '2026-11-30',
            'company_id': self.company.id,
            'state': 'calculated',
            'calculation_version': 2,
        }
        vals.update(extra)
        return self.env['htor.run'].create(vals)

    def _make_line(self, run, name='Review Emp', emp_id=None, **extra):
        emp_vals = {'name': name, 'company_id': self.company.id}
        emp = self.env['hr.employee'].create(emp_vals)
        vals = {
            'run_id': run.id,
            'employee_id': emp.id,
            'category': 'terminated',
            'corr_extra_h': 1.0,
            'corr_pto_h': 2.0,
            'corr_annual_d': 0.5,
            'odoo_extra_h': 0.0,
            'odoo_pto_h': 0.0,
            'odoo_annual_d': 1.0,
        }
        vals.update(extra)
        return self.env['htor.employee'].create(vals)

    def _pto_case(self, line, delta=12.0):
        return {
            'employee_id': line.employee_id.id,
            'employee_name': line.employee_id.name,
            'total_delta_h': delta,
            'old_months': [0.0],
            'new_months': [delta],
            'months': [{
                'period': ['2026-10-01', '2026-10-31'],
                'old_earned_pto_h': 0.0,
                'new_earned_pto_h': delta,
                'delta_h': delta,
                'attendance_ids': [101, 102],
                'attendance_rows': [
                    {'id': 101, 'check_in': '2026-10-22 04:00:00', 'worked_hours': 8.0},
                    {'id': 102, 'check_in': '2026-10-23 04:00:00', 'worked_hours': 4.0},
                ],
            }],
        }

    def _annual_case(self, line, prev=17.32, curr=11.32):
        return {
            'employee_id': line.employee_id.id,
            'employee_name': line.employee_id.name,
            'previous_odoo_annual_d': prev,
            'current_odoo_annual_d': curr,
            'difference_d': curr - prev,
        }

    def test_approve_blocked_when_pto_review_unresolved(self):
        run = self._make_run()
        line = self._make_line(run, name='PTO Gate Emp')
        run.action_register_balance_review_cases(pto_cases=[self._pto_case(line)])
        self.assertEqual(
            len(run.exception_ids.filtered(
                lambda e: e.code == 'pto_rest_ot_discrepancy' and not e.resolved)),
            1,
        )
        with self.assertRaises(UserError) as err:
            run.action_approve()
        self.assertIn('pto_rest_ot_discrepancy', str(err.exception))
        self.assertEqual(run.state, 'calculated')

    def test_approve_blocked_when_annual_review_unresolved(self):
        run = self._make_run()
        line = self._make_line(run, name='Annual Gate Emp')
        run.action_register_balance_review_cases(annual_cases=[self._annual_case(line)])
        with self.assertRaises(UserError) as err:
            run.action_approve()
        self.assertIn('odoo_annual_balance_drift', str(err.exception))

    def test_apply_blocked_with_snapshot_if_review_unresolved(self):
        run = self._make_run()
        line = self._make_line(run, name='Apply Gate Emp')
        run.action_register_balance_review_cases(pto_cases=[self._pto_case(line)])
        snap = run._htor_freeze_preview_snapshot()
        run.write({
            'state': 'approved',
            'preview_snapshot_id': snap.id,
            'approved_at': '2026-12-17 00:00:00',
            'approved_by': self.env.uid,
        })

        def _live(_line):
            sl = snap.line_ids[:1]
            return (sl.odoo_extra_h, sl.odoo_pto_h, sl.odoo_annual_d)

        with patch.object(htor_run_mod, '_read_live_odoo_balances', side_effect=_live):
            with self.assertRaises(UserError) as err:
                run.action_apply_corrections()
        self.assertIn('Apply blocked', str(err.exception))
        self.assertIn('pto_rest_ot_discrepancy', str(err.exception))
        self.assertFalse(run.allocation_ids)

    def test_resolving_balance_review_does_not_change_corr(self):
        run = self._make_run()
        line = self._make_line(run, name='No Silent Corr', corr_extra_h=3.5, corr_pto_h=4.5, corr_annual_d=1.25)
        run.action_register_balance_review_cases(pto_cases=[self._pto_case(line)])
        exc = run.exception_ids.filtered(lambda e: e.code == 'pto_rest_ot_discrepancy')[:1]
        before = (line.corr_extra_h, line.corr_pto_h, line.corr_annual_d)
        wiz = self.env['htor.exception.review.wizard'].create({
            'exception_id': exc.id,
            'run_id': run.id,
            'employee_line_id': line.id,
            'code': 'pto_rest_ot_discrepancy',
            'balance_decision': 'confirm_source',
            'reason': 'HR confirmed attendance source for rest-OT month',
        })
        wiz.action_apply_decision()
        self.assertTrue(exc.resolved)
        self.assertEqual(exc.review_decision, 'confirm_source')
        self.assertEqual(
            (line.corr_extra_h, line.corr_pto_h, line.corr_annual_d),
            before,
        )
        # Preview invalidated; no silent Approve
        self.assertFalse(run.preview_snapshot_id)
        self.assertEqual(run.state, 'calculated')

    def test_recalc_creates_new_calc_version_and_snapshot(self):
        run = self._make_run(state='calculated', calculation_version=2)
        line = self._make_line(run, name='Recalc Ver Emp')
        run.action_register_balance_review_cases(annual_cases=[self._annual_case(line)])
        exc = run.exception_ids.filtered(lambda e: e.code == 'odoo_annual_balance_drift')[:1]
        snap_v2 = run._htor_freeze_preview_snapshot()
        run.write({'preview_snapshot_id': snap_v2.id, 'state': 'approved'})
        wiz = self.env['htor.exception.review.wizard'].create({
            'exception_id': exc.id,
            'run_id': run.id,
            'employee_line_id': line.id,
            'code': 'odoo_annual_balance_drift',
            'balance_decision': 'request_recalc',
            'reason': 'Need full recalculation after Annual basis decision',
        })
        wiz.action_apply_decision()
        self.assertEqual(snap_v2.state, 'superseded')
        self.assertFalse(run.preview_snapshot_id)
        self.assertEqual(run.state, 'calculated')
        # Explicit recalculate bumps version without depending on full PFR engine
        run.write({'state': 'validated'})
        with patch.object(type(run.employee_ids), '_htor_calculate', lambda self: True):
            run.action_calculate()
        self.assertEqual(run.calculation_version, 3)
        self.assertEqual(run.state, 'calculated')
        snap_v3 = run._htor_freeze_preview_snapshot()
        self.assertEqual(snap_v3.calculation_version, 3)
        self.assertNotEqual(snap_v3.id, snap_v2.id)
        self.assertTrue(run.preview_snapshot_ids.filtered(lambda s: s.state == 'superseded'))

    def test_review_decisions_are_auditable(self):
        run = self._make_run()
        line = self._make_line(run, name='Audit Emp')
        run.action_register_balance_review_cases(
            pto_cases=[self._pto_case(line)],
            annual_cases=[self._annual_case(line, prev=18.97, curr=17.97)],
        )
        pto_exc = run.exception_ids.filtered(lambda e: e.code == 'pto_rest_ot_discrepancy')[:1]
        self.assertTrue(pto_exc.evidence_json)
        self.assertIn('attendance', pto_exc.evidence_json)
        self.assertEqual(pto_exc.review_status, 'pending')
        wiz = self.env['htor.exception.review.wizard'].create({
            'exception_id': pto_exc.id,
            'run_id': run.id,
            'employee_line_id': line.id,
            'code': 'pto_rest_ot_discrepancy',
            'balance_decision': 'reject_source',
            'reason': 'Rest-day OT coding incorrect; reject v2 PTO source',
        })
        wiz.action_apply_decision()
        self.assertEqual(pto_exc.review_decision, 'reject_source')
        self.assertEqual(pto_exc.review_decision_by, self.env.user)
        self.assertTrue(pto_exc.review_decision_at)
        self.assertIn('reject', (pto_exc.review_decision_reason or '').lower())
        overrides = line.override_ids.filtered(
            lambda o: 'pto_rest_ot_discrepancy' in (o.field_name or ''))
        self.assertTrue(overrides)
        self.assertEqual(overrides[:1].user_id, self.env.user)
        self.assertTrue(overrides[:1].reason)

    def test_mark_resolved_without_wizard_blocked(self):
        run = self._make_run()
        line = self._make_line(run, name='No Bypass Emp')
        run.action_register_balance_review_cases(pto_cases=[self._pto_case(line)])
        exc = run.exception_ids.filtered(lambda e: e.code == 'pto_rest_ot_discrepancy')[:1]
        with self.assertRaises(UserError):
            exc.mark_resolved()
        self.assertFalse(exc.resolved)

    def test_balance_reviews_survive_employee_recalc(self):
        run = self._make_run()
        line = self._make_line(run, name='Survive Recalc Emp')
        run.action_register_balance_review_cases(pto_cases=[self._pto_case(line)])
        other = self.env['htor.exception'].create({
            'run_id': run.id,
            'employee_line_id': line.id,
            'code': 'ephemeral_note',
            'name': 'should be cleared on recalc',
            'requires_review': False,
        })
        self.assertTrue(run.exception_ids.filtered(lambda e: e.code == 'pto_rest_ot_discrepancy'))

        def _calc_preserve(self):
            from odoo.addons.historical_timeoff_recon.models.htor_exception import (
                BALANCE_REVIEW_CODES,
            )
            self.env['htor.exception'].search([
                ('employee_line_id', '=', self.id),
                ('code', 'not in', list(BALANCE_REVIEW_CODES)),
            ]).unlink()

        with patch.object(type(line), '_htor_calculate_one', _calc_preserve):
            line.action_recalculate_one()
        self.assertFalse(other.exists())
        self.assertTrue(
            run.exception_ids.filtered(
                lambda e: e.code == 'pto_rest_ot_discrepancy' and not e.resolved)
        )

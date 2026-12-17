# -*- coding: utf-8 -*-
"""Preview Snapshot Protection: freeze on Approve, gate Apply, no live recalc."""
import json
from unittest.mock import patch

from odoo.exceptions import UserError
from odoo.tests.common import TransactionCase

from odoo.addons.historical_timeoff_recon.models import htor_run as htor_run_mod


class TestHtorPreviewSnapshotProtection(TransactionCase):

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

    def _make_line(self, run, name='Snap Emp', **extra):
        emp = self.env['hr.employee'].create({
            'name': name,
            'company_id': self.company.id,
        })
        vals = {
            'run_id': run.id,
            'employee_id': emp.id,
            'category': 'terminated',
            'recon_extra_h': 10.0,
            'recon_pto_h': 8.0,
            'recon_annual_regular_d': 1.0,
            'recon_annual_accrual_d': 2.0,
            'recon_annual_d': 3.0,
            'odoo_extra_h': 4.0,
            'odoo_pto_h': 2.0,
            'odoo_annual_d': 1.0,
            'corr_extra_h': 6.0,   # already weighted hours
            'corr_pto_h': 6.0,     # already weighted hours
            'corr_annual_d': 2.0,  # days
        }
        vals.update(extra)
        return self.env['htor.employee'].create(vals)

    def _live_from_snapshot(self, run):
        def _live(_line):
            sl = run.preview_snapshot_id.line_ids[0]
            return (sl.odoo_extra_h, sl.odoo_pto_h, sl.odoo_annual_d)
        return _live

    def test_approve_freezes_immutable_snapshot(self):
        run = self._make_run()
        line = self._make_line(run)
        run.action_approve()
        self.assertEqual(run.state, 'approved')
        snap = run.preview_snapshot_id
        self.assertTrue(snap)
        self.assertEqual(snap.state, 'active')
        self.assertEqual(snap.calculation_version, 2)
        self.assertEqual(len(snap.line_ids), 1)
        sl = snap.line_ids[0]
        self.assertEqual(sl.employee_line_id, line)
        self.assertAlmostEqual(sl.odoo_extra_h, 4.0)
        self.assertAlmostEqual(sl.odoo_pto_h, 2.0)
        self.assertAlmostEqual(sl.odoo_annual_d, 1.0)
        self.assertAlmostEqual(sl.corr_extra_h, 6.0)
        self.assertAlmostEqual(sl.corr_pto_h, 6.0)
        self.assertAlmostEqual(sl.corr_annual_d, 2.0)
        self.assertIn('weighted', (sl.units_note or '').lower())
        self.assertIn('calculation_version', snap.source_identifiers or '')
        self.assertIn('calc v2', run.approval_scope_display)

    def test_apply_succeeds_when_balances_match_snapshot(self):
        run = self._make_run()
        self._make_line(run)
        run.action_approve()
        snap = run.preview_snapshot_id

        with patch.object(htor_run_mod, '_read_live_odoo_balances', side_effect=self._live_from_snapshot(run)):
            run.action_apply_corrections()
        self.assertEqual(run.state, 'applied')
        self.assertEqual(snap.state, 'applied')
        applied = run.allocation_ids.filtered(lambda a: a.state == 'applied')
        self.assertTrue(applied)
        kinds = set(applied.mapped('kind'))
        self.assertEqual(kinds, {'extra', 'pto', 'annual'})
        extra = applied.filtered(lambda a: a.kind == 'extra')
        self.assertAlmostEqual(extra.correction_days, 0.75)  # 6h / 8, no remultiply
        pto = applied.filtered(lambda a: a.kind == 'pto')
        self.assertAlmostEqual(pto.correction_days, 0.75)
        annual = applied.filtered(lambda a: a.kind == 'annual')
        self.assertAlmostEqual(annual.correction_days, 2.0)

    def test_apply_blocked_when_extra_balance_changes(self):
        run = self._make_run()
        self._make_line(run)
        run.action_approve()

        with patch.object(htor_run_mod, '_read_live_odoo_balances', return_value=(99.0, 2.0, 1.0)):
            with self.assertRaises(UserError) as err:
                run.action_apply_corrections()
        msg = str(err.exception)
        self.assertIn('Apply blocked', msg)
        self.assertIn('Extra', msg)
        self.assertEqual(run.state, 'approved')
        self.assertFalse(run.allocation_ids.filtered(lambda a: a.state == 'applied'))

    def test_apply_blocked_when_pto_balance_changes(self):
        run = self._make_run()
        self._make_line(run)
        run.action_approve()

        with patch.object(htor_run_mod, '_read_live_odoo_balances', return_value=(4.0, 50.0, 1.0)):
            with self.assertRaises(UserError) as err:
                run.action_apply_corrections()
        self.assertIn('PTO', str(err.exception))
        self.assertEqual(run.state, 'approved')
        self.assertFalse(run.allocation_ids)

    def test_apply_blocked_when_annual_balance_changes(self):
        run = self._make_run()
        self._make_line(run)
        run.action_approve()

        with patch.object(htor_run_mod, '_read_live_odoo_balances', return_value=(4.0, 2.0, 9.5)):
            with self.assertRaises(UserError) as err:
                run.action_apply_corrections()
        self.assertIn('Annual', str(err.exception))
        self.assertFalse(run.allocation_ids)

    def test_apply_blocked_when_calculation_version_stale(self):
        run = self._make_run(calculation_version=2)
        self._make_line(run)
        run.action_approve()
        run.write({'calculation_version': 3})

        with patch.object(htor_run_mod, '_read_live_odoo_balances', side_effect=self._live_from_snapshot(run)):
            with self.assertRaises(UserError) as err:
                run.action_apply_corrections()
        self.assertIn('calculation version', str(err.exception).lower())
        self.assertFalse(run.allocation_ids)

    def test_apply_uses_frozen_corr_not_live_line_corr(self):
        """If someone edits line.corr_* after approve, Apply still uses snapshot."""
        run = self._make_run()
        line = self._make_line(run, corr_extra_h=6.0)
        run.action_approve()
        line.write({'corr_extra_h': 999.0, 'corr_pto_h': 999.0, 'corr_annual_d': 999.0})

        with patch.object(htor_run_mod, '_read_live_odoo_balances', side_effect=self._live_from_snapshot(run)):
            run.action_apply_corrections()
        extra = run.allocation_ids.filtered(lambda a: a.kind == 'extra' and a.state == 'applied')
        self.assertAlmostEqual(extra.correction_days, 0.75)  # frozen 6h/8, not 999
        annual = run.allocation_ids.filtered(lambda a: a.kind == 'annual')
        self.assertAlmostEqual(annual.correction_days, 2.0)

    def test_duplicate_apply_blocked_after_success(self):
        run = self._make_run()
        self._make_line(run)
        run.action_approve()

        with patch.object(htor_run_mod, '_read_live_odoo_balances', side_effect=self._live_from_snapshot(run)):
            run.action_apply_corrections()
            count1 = len(run.allocation_ids.filtered(lambda a: a.state == 'applied'))
            with self.assertRaises(UserError) as err:
                run.action_apply_corrections()
        msg = str(err.exception).lower()
        self.assertTrue('already applied' in msg or 'only approved' in msg)
        count2 = len(run.allocation_ids.filtered(lambda a: a.state == 'applied'))
        self.assertEqual(count1, count2)
        self.assertEqual(count1, 3)

    def test_failed_apply_leaves_no_allocations_retry_ok(self):
        run = self._make_run()
        self._make_line(run)
        run.action_approve()

        with patch.object(htor_run_mod, '_read_live_odoo_balances', return_value=(0.0, 0.0, 0.0)):
            with self.assertRaises(UserError):
                run.action_apply_corrections()
        self.assertFalse(run.allocation_ids)
        self.assertEqual(run.state, 'approved')

        with patch.object(htor_run_mod, '_read_live_odoo_balances', side_effect=self._live_from_snapshot(run)):
            run.action_apply_corrections()
        self.assertEqual(run.state, 'applied')
        self.assertEqual(len(run.allocation_ids.filtered(lambda a: a.state == 'applied')), 3)

    def test_calculate_blocked_when_approved(self):
        run = self._make_run()
        self._make_line(run)
        run.action_approve()
        with self.assertRaises(UserError):
            run.action_calculate()

    def test_weighted_units_and_no_remultiply_in_settings(self):
        run = self._make_run()
        self._make_line(run)
        run.action_approve()
        settings = json.loads(run.preview_snapshot_id.settings_snapshot or '{}')
        self.assertEqual(settings.get('extra_pto_units'), 'weighted_hours')
        self.assertEqual(settings.get('annual_units'), 'days')
        self.assertIs(settings.get('apply_remultiply'), False)
        source = json.loads(run.preview_snapshot_id.source_identifiers or '{}')
        self.assertEqual(source.get('units', {}).get('extra'), 'weighted_hours')
        self.assertEqual(source.get('units', {}).get('pto'), 'weighted_hours')
        self.assertEqual(source.get('units', {}).get('annual'), 'days')
        self.assertIs(source.get('units', {}).get('remultiply_at_apply'), False)

    def test_frozen_snapshot_orm_immutable(self):
        run = self._make_run()
        self._make_line(run)
        run.action_approve()
        snap = run.preview_snapshot_id
        with self.assertRaises(UserError):
            snap.write({'calculation_version': 999})
        with self.assertRaises(UserError):
            snap.line_ids[:1].write({'corr_extra_h': 12345.0})
        # Controlled state transition still allowed
        snap.write({'state': 'superseded'})
        self.assertEqual(snap.state, 'superseded')

    def test_v1_v2_snapshots_preserved_on_reapprove(self):
        run = self._make_run(calculation_version=1)
        self._make_line(run, name='Preserve Emp')
        run.action_approve()
        snap_v1 = run.preview_snapshot_id
        self.assertEqual(snap_v1.calculation_version, 1)

        # Reset + bump version + re-approve keeps prior snapshot as superseded
        run.action_reset_draft()
        run.write({'state': 'calculated', 'calculation_version': 2})
        run.action_approve()
        snap_v2 = run.preview_snapshot_id
        self.assertEqual(snap_v2.calculation_version, 2)
        self.assertEqual(snap_v1.state, 'superseded')
        self.assertEqual(snap_v2.state, 'active')
        self.assertEqual(len(run.preview_snapshot_ids), 2)

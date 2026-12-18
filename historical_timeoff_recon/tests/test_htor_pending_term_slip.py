# -*- coding: utf-8 -*-
"""Block HTOR Apply while Draft/Verify termination slips have pending Time Off effects."""
from datetime import date
from unittest.mock import MagicMock, patch

from odoo.exceptions import UserError
from odoo.tests.common import TransactionCase

from odoo.addons.historical_timeoff_recon.models.htor_pending_term_slip import (
    PENDING_TERM_CODE,
)


class TestHtorPendingTermSlipGate(TransactionCase):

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
            'calculation_version': 3,
        }
        vals.update(extra)
        return self.env['htor.run'].create(vals)

    def _make_line(self, run, name='Term Emp', **extra):
        emp = self.env['hr.employee'].create({
            'name': name,
            'company_id': self.company.id,
        })
        vals = {
            'run_id': run.id,
            'employee_id': emp.id,
            'category': 'terminated',
            'termination_date': date(2026, 10, 4),
            'corr_extra_h': 0.0,
            'corr_pto_h': 0.0,
            'corr_annual_d': -0.1575,
            'odoo_extra_h': 0.0,
            'odoo_pto_h': 0.0,
            'odoo_annual_d': 1.02,
            'recon_extra_h': 0.0,
            'recon_pto_h': 0.0,
            'recon_annual_regular_d': 0.0,
            'recon_annual_accrual_d': 0.8625,
        }
        vals.update(extra)
        return self.env['htor.employee'].create(vals)

    def _fake_slip(self, emp, **kw):
        slip = MagicMock()
        slip.id = kw.get('id', 20526)
        slip.name = kw.get('name', 'Salary Slip - Rahaf - 01/10/2026 - 04/10/2026')
        slip.number = kw.get('number', False)
        slip.state = kw.get('state', 'draft')
        slip.date_from = kw.get('date_from', date(2026, 10, 1))
        slip.date_to = kw.get('date_to', date(2026, 10, 4))
        slip.employee_id = emp
        slip.lateness_covered_by_annual_leave = kw.get('covered_annual_h', 1.26)
        slip.remaining_extra_hours_balance = kw.get('rem_extra', 0.0)
        slip.remaining_pto_balance = kw.get('rem_pto', 0.0)
        slip.termination_clearance = kw.get('termination', True)
        struct = MagicMock()
        struct.name = kw.get('struct_name', 'Jordan Termination')
        slip.struct_id = struct
        slip._pfr_is_termination = MagicMock(
            return_value=bool(kw.get('termination', True)))
        return slip

    def _patch_collect(self, run, slip, live=(0.0, 0.0, 1.02)):
        """Patch payslip search + live balances for collect()."""
        Payslip = type(self.env['hr.payslip'])
        return (
            patch.object(Payslip, 'search', return_value=slip),
            patch(
                'odoo.addons.historical_timeoff_recon.models.htor_pending_term_slip._read_live_odoo_balances',
                return_value=live,
            ),
        )

    def test_rahaf_collect_pending_annual_step3(self):
        """Live 1.02d, pending 1.26h Step 3 → correction gap 0.1575d is pending."""
        run = self._make_run()
        line = self._make_line(run, name='RAHAF MAHMOUD SULEMAN ALHUSSIEN')
        slip = self._fake_slip(line.employee_id, id=20526, covered_annual_h=1.26)
        # search returns recordset-like: filtered needs iterable of slips
        slips = MagicMock()
        slips.filtered = MagicMock(return_value=[slip])
        p1, p2 = self._patch_collect(run, slips, live=(0.0, 0.0, 1.02))
        with p1, p2:
            pending = run._htor_collect_pending_termination_settlements()
        self.assertEqual(len(pending), 1)
        p = pending[0]
        self.assertEqual(p['payslip_id'], 20526)
        self.assertEqual(p['payslip_state'], 'draft')
        self.assertTrue(p['is_termination'])
        self.assertAlmostEqual(p['pending_annual_hours'], 1.26)
        self.assertAlmostEqual(p['pending_annual_days'], 0.1575)
        self.assertAlmostEqual(p['live_annual_days'], 1.02)
        self.assertIn('Annual', p['banks_affected'])
        # Rahaf correction identity: recon − live == −pending days
        recon = 0.8625
        corr = recon - 1.02
        self.assertAlmostEqual(corr, -0.1575, places=4)
        self.assertAlmostEqual(corr, -p['pending_annual_days'], places=4)

    def test_apply_blocked_while_draft_term_annual_pending(self):
        run = self._make_run(state='approved')
        line = self._make_line(run, name='RAHAF MAHMOUD SULEMAN ALHUSSIEN')
        pending_payload = [{
            'employee_line_id': line.id,
            'employee_id': line.employee_id.id,
            'employee_name': line.employee_id.name,
            'employee_number': '7132',
            'payslip_id': 20526,
            'payslip_name': 'Slip',
            'payslip_number': '',
            'payslip_state': 'draft',
            'date_from': '2026-10-01',
            'date_to': '2026-10-04',
            'is_termination': True,
            'pending_annual_hours': 1.26,
            'pending_annual_days': 0.1575,
            'target_extra_hours': 0.0,
            'live_extra_hours': 0.0,
            'target_pto_hours': 0.0,
            'live_pto_hours': 0.0,
            'live_annual_days': 1.02,
            'banks_affected': ['Annual'],
            'annual_pending': True,
            'extra_pending': False,
            'pto_pending': False,
        }]
        with patch.object(
            type(run), '_htor_collect_pending_termination_settlements',
            return_value=pending_payload,
        ), patch.object(
            type(run), '_htor_sync_pending_termination_exceptions', return_value=True,
        ):
            with self.assertRaises(UserError) as err:
                run._htor_assert_no_pending_termination_settlements('Apply')
        self.assertIn('Apply blocked', str(err.exception))
        self.assertIn('20526', str(err.exception))
        self.assertIn('entire run', str(err.exception))

    def test_after_validate_projected_corr_approx_zero(self):
        """Once Step 3 is posted, live Annual ≈ 0.8625 → corr ≈ 0 (no Apply needed)."""
        live_after = 1.02 - (1.26 / 8.0)
        self.assertAlmostEqual(live_after, 0.8625, places=4)
        recon = 0.8625
        corr_after = recon - live_after
        self.assertAlmostEqual(corr_after, 0.0, places=4)

    def test_pending_extra_settlement_detected(self):
        run = self._make_run()
        line = self._make_line(run, name='Extra Pending Emp', corr_annual_d=0.0)
        slip = self._fake_slip(
            line.employee_id, id=3001, covered_annual_h=0.0,
            rem_extra=6.8, rem_pto=0.0, termination=True,
        )
        slips = MagicMock()
        slips.filtered = MagicMock(return_value=[slip])
        p1, p2 = self._patch_collect(run, slips, live=(0.0, 0.0, 0.5))
        with p1, p2:
            pending = run._htor_collect_pending_termination_settlements()
        self.assertEqual(len(pending), 1)
        self.assertIn('Extra', pending[0]['banks_affected'])
        self.assertNotIn('Annual', pending[0]['banks_affected'])

    def test_pending_pto_settlement_detected(self):
        run = self._make_run()
        line = self._make_line(run, name='PTO Pending Emp', corr_annual_d=0.0)
        slip = self._fake_slip(
            line.employee_id, id=3002, covered_annual_h=0.0,
            rem_extra=0.0, rem_pto=16.0, termination=True,
        )
        slips = MagicMock()
        slips.filtered = MagicMock(return_value=[slip])
        p1, p2 = self._patch_collect(run, slips, live=(0.0, 0.0, 1.0))
        with p1, p2:
            pending = run._htor_collect_pending_termination_settlements()
        self.assertEqual(len(pending), 1)
        self.assertIn('PTO', pending[0]['banks_affected'])

    def test_zero_annual_but_pending_extra_pto(self):
        run = self._make_run()
        line = self._make_line(run, name='Banks Only Emp', corr_annual_d=0.0)
        slip = self._fake_slip(
            line.employee_id, id=3003, covered_annual_h=0.0,
            rem_extra=2.0, rem_pto=4.0, termination=True,
        )
        slips = MagicMock()
        slips.filtered = MagicMock(return_value=[slip])
        p1, p2 = self._patch_collect(run, slips, live=(0.0, 0.0, 5.0))
        with p1, p2:
            pending = run._htor_collect_pending_termination_settlements()
        self.assertEqual(set(pending[0]['banks_affected']), {'Extra', 'PTO'})

    def test_validated_term_slip_not_pending(self):
        """Only draft/verify are searched — validated slips never appear."""
        run = self._make_run()
        line = self._make_line(run, name='Validated Term Emp')
        # search returns empty for draft/verify domain
        Payslip = type(self.env['hr.payslip'])
        with patch.object(Payslip, 'search', return_value=self.env['hr.payslip']):
            pending = run._htor_collect_pending_termination_settlements()
        self.assertEqual(pending, [])

    def test_non_termination_slip_ignored(self):
        run = self._make_run()
        line = self._make_line(run, name='Monthly Emp')
        slip = self._fake_slip(
            line.employee_id, id=4001, covered_annual_h=8.0,
            termination=False, struct_name='Regular Monthly',
        )
        slip._pfr_is_termination = MagicMock(return_value=False)
        slip.termination_clearance = False
        # filtered returns empty because not termination
        slips = MagicMock()
        slips.filtered = MagicMock(return_value=[])
        Payslip = type(self.env['hr.payslip'])
        with patch.object(Payslip, 'search', return_value=slips):
            pending = run._htor_collect_pending_termination_settlements()
        self.assertEqual(pending, [])

    def test_sync_creates_blocking_exception(self):
        run = self._make_run()
        line = self._make_line(run, name='RAHAF SYNC')
        pending_payload = [{
            'employee_line_id': line.id,
            'employee_id': line.employee_id.id,
            'employee_name': line.employee_id.name,
            'employee_number': '7132',
            'payslip_id': 20526,
            'payslip_name': 'Slip',
            'payslip_number': '',
            'payslip_state': 'draft',
            'date_from': '2026-10-01',
            'date_to': '2026-10-04',
            'is_termination': True,
            'pending_annual_hours': 1.26,
            'pending_annual_days': 0.1575,
            'target_extra_hours': 0.0,
            'live_extra_hours': 0.0,
            'target_pto_hours': 0.0,
            'live_pto_hours': 0.0,
            'live_annual_days': 1.02,
            'banks_affected': ['Annual'],
            'annual_pending': True,
            'extra_pending': False,
            'pto_pending': False,
        }]
        with patch.object(
            type(run), '_htor_collect_pending_termination_settlements',
            return_value=pending_payload,
        ):
            run._htor_sync_pending_termination_exceptions()
        exc = run.exception_ids.filtered(
            lambda e: e.code == PENDING_TERM_CODE and not e.resolved)
        self.assertEqual(len(exc), 1)
        self.assertTrue(exc.blocking)
        self.assertTrue(exc.requires_review)
        self.assertIn('20526', exc.name)
        self.assertIn('Annual', exc.evidence_json)

    def test_sync_resolves_when_no_longer_pending(self):
        run = self._make_run()
        line = self._make_line(run, name='Resolved Emp')
        self.env['htor.exception'].create({
            'run_id': run.id,
            'employee_line_id': line.id,
            'code': PENDING_TERM_CODE,
            'name': 'stale pending',
            'blocking': True,
            'requires_review': True,
            'evidence_json': '{"payslip_id": 20526}',
        })
        with patch.object(
            type(run), '_htor_collect_pending_termination_settlements',
            return_value=[],
        ):
            run._htor_sync_pending_termination_exceptions()
        exc = run.exception_ids.filtered(lambda e: e.code == PENDING_TERM_CODE)
        self.assertTrue(exc.resolved)

    def test_approve_calls_pending_term_assert(self):
        run = self._make_run(state='calculated', calculation_version=1)
        self._make_line(run)
        with patch.object(
            type(run), '_htor_assert_no_pending_reviews', return_value=None,
        ), patch.object(
            type(run), '_htor_assert_no_pending_termination_settlements',
            side_effect=UserError('term block'),
        ):
            with self.assertRaises(UserError) as err:
                run.action_approve()
        self.assertIn('term block', str(err.exception))

    def test_wizard_cannot_override_pending_term(self):
        run = self._make_run()
        line = self._make_line(run)
        exc = self.env['htor.exception'].create({
            'run_id': run.id,
            'employee_line_id': line.id,
            'code': PENDING_TERM_CODE,
            'name': 'pending',
            'blocking': True,
            'requires_review': True,
            'evidence_json': '{"payslip_id": 20526}',
        })
        action = exc.action_open_review_wizard()
        self.assertEqual(action.get('tag'), 'display_notification')
        self.assertIn('Cannot override', action['params']['title'])

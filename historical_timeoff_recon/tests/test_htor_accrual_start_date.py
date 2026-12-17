# -*- coding: utf-8 -*-
"""Historical accrual start date: ignore Odoo allocation.date_from for recon."""
from datetime import date
from types import SimpleNamespace

from odoo.tests.common import TransactionCase

from odoo.addons.historical_timeoff_recon.models.htor_accrual import daily_added_days


def _level(**kwargs):
    defaults = dict(
        id=1, start_count=0, start_type='day', sequence=1,
        added_value=0.039, added_value_type='day', frequency='daily',
        cap_accrued_time_yearly=False, maximum_leave_yearly=0.0,
    )
    defaults.update(kwargs)
    return SimpleNamespace(**defaults)


def _plan(levels, name='Annual Leave Monthly Accrual test'):
    return SimpleNamespace(id=99, name=name, level_ids=levels, display_name=name)


class TestHtorAccrualStartDate(TransactionCase):
    """Credit window uses max(period_from, hire), never allocation.date_from."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.htor_run = cls.env['htor.run'].create({
            'date_from': '2026-08-01',
            'date_to': '2026-11-30',
            'company_id': cls.company.id,
        })
        cls.emp = cls.env['hr.employee'].create({
            'name': 'HTOR Accrual Start Emp',
            'company_id': cls.company.id,
        })
        cls.line = cls.env['htor.employee'].create({
            'run_id': cls.htor_run.id,
            'employee_id': cls.emp.id,
            'hire_date': date(2022, 9, 21),
            'termination_date': date(2026, 9, 20),
        })
        cls.plan = _plan([_level()])
        cls.rate = daily_added_days(_level())  # 0.039

    def _sim(self, period_from, period_to, hire=None, term=None, alloc_from=None, alloc_to=None,
             yearly=None):
        if hire is not None:
            self.line.hire_date = hire
        if term is not None:
            self.line.termination_date = term
        alloc = SimpleNamespace(
            date_from=alloc_from,
            date_to=alloc_to,
        )
        days, yearly_after = self.line._htor_simulate_accrual_month(
            self.emp, self.plan, alloc, date(2022, 9, 21),
            period_from, period_to, yearly or {},
        )
        return days, yearly_after

    def test_hired_before_recon_alloc_sep1_august_full(self):
        """Alloc date_from=Sep 1 must NOT zero August; expect 31 × 0.039."""
        days, _ = self._sim(
            date(2026, 8, 1), date(2026, 8, 31),
            hire=date(2022, 9, 21),
            term=date(2026, 9, 20),
            alloc_from=date(2026, 9, 1),
            alloc_to=date(2026, 9, 20),
        )
        self.assertAlmostEqual(days, round(31 * 0.039, 6))
        self.assertAlmostEqual(days, 1.209)

    def test_hired_before_recon_alloc_sep1_september_partial(self):
        """Sep 1–20 with term Sep 20 → 20 × 0.039 = 0.78."""
        days, _ = self._sim(
            date(2026, 9, 1), date(2026, 9, 20),
            hire=date(2022, 9, 21),
            term=date(2026, 9, 20),
            alloc_from=date(2026, 9, 1),
            alloc_to=date(2026, 9, 20),
        )
        self.assertAlmostEqual(days, round(20 * 0.039, 6))
        self.assertAlmostEqual(days, 0.78)

    def test_odoo_allocation_date_from_does_not_delay_start(self):
        """Same August window with late vs early alloc.date_from → identical days."""
        self.line.termination_date = False
        d_late, _ = self._sim(
            date(2026, 8, 1), date(2026, 8, 31),
            hire=date(2020, 1, 1),
            alloc_from=date(2026, 9, 1), alloc_to=None,
        )
        d_early, _ = self._sim(
            date(2026, 8, 1), date(2026, 8, 31),
            hire=date(2020, 1, 1),
            alloc_from=date(2025, 1, 1), alloc_to=None,
        )
        d_none, _ = self._sim(
            date(2026, 8, 1), date(2026, 8, 31),
            hire=date(2020, 1, 1),
            alloc_from=None, alloc_to=None,
        )
        self.assertAlmostEqual(d_late, d_early)
        self.assertAlmostEqual(d_late, d_none)
        self.assertAlmostEqual(d_late, round(31 * 0.039, 6))

    def test_hired_aug_15_partial_august(self):
        """Aug 1–14 = 0; Aug 15–31 = 17 × 0.039 (caller passes hire as period_from)."""
        self.line.termination_date = False
        # Mimic caller: period_from raised to hire
        days, _ = self._sim(
            date(2026, 8, 15), date(2026, 8, 31),
            hire=date(2026, 8, 15),
            alloc_from=date(2026, 9, 1),  # must not matter
            alloc_to=None,
        )
        self.assertAlmostEqual(days, round(17 * 0.039, 6))
        self.assertAlmostEqual(days, 0.663)

    def test_hired_aug_15_pre_hire_window_zero_via_max(self):
        """If period were full August but hire=Aug 15, max(hire) zeros pre-hire days."""
        self.line.termination_date = False
        days, _ = self._sim(
            date(2026, 8, 1), date(2026, 8, 31),
            hire=date(2026, 8, 15),
            alloc_from=None, alloc_to=None,
        )
        self.assertAlmostEqual(days, round(17 * 0.039, 6))

    def test_hired_sep_1_no_august(self):
        self.line.termination_date = False
        days, _ = self._sim(
            date(2026, 8, 1), date(2026, 8, 31),
            hire=date(2026, 9, 1),
            alloc_from=date(2026, 9, 1), alloc_to=None,
        )
        self.assertAlmostEqual(days, 0.0)

    def test_hired_sep_1_starts_september(self):
        self.line.termination_date = False
        days, _ = self._sim(
            date(2026, 9, 1), date(2026, 9, 30),
            hire=date(2026, 9, 1),
            alloc_from=date(2026, 9, 15),  # must not delay past hire/period
            alloc_to=None,
        )
        self.assertAlmostEqual(days, round(30 * 0.039, 6))

    def test_terminated_sep_20_stops(self):
        days, _ = self._sim(
            date(2026, 9, 1), date(2026, 9, 30),
            hire=date(2022, 9, 21),
            term=date(2026, 9, 20),
            alloc_from=date(2026, 9, 1),
            alloc_to=None,
        )
        self.assertAlmostEqual(days, round(20 * 0.039, 6))

    def test_no_accrual_after_termination(self):
        days, _ = self._sim(
            date(2026, 10, 1), date(2026, 10, 31),
            hire=date(2022, 9, 21),
            term=date(2026, 9, 20),
            alloc_from=date(2026, 9, 1),
            alloc_to=None,
        )
        # credit_from Oct 1 > credit_to Sep 20 → invalid window → 0
        self.assertAlmostEqual(days, 0.0)

    def test_terminated_during_august(self):
        days, _ = self._sim(
            date(2026, 8, 1), date(2026, 8, 31),
            hire=date(2020, 1, 1),
            term=date(2026, 8, 10),
            alloc_from=date(2026, 9, 1),  # must not zero Aug 1–10
            alloc_to=date(2026, 8, 10),
        )
        self.assertAlmostEqual(days, round(10 * 0.039, 6))

    def test_alloc_date_to_still_caps(self):
        """Allocation date_to still ends credit early when before period_to."""
        self.line.termination_date = False
        days, _ = self._sim(
            date(2026, 8, 1), date(2026, 8, 31),
            hire=date(2020, 1, 1),
            alloc_from=date(2026, 9, 1),  # ignored for start
            alloc_to=date(2026, 8, 15),
        )
        self.assertAlmostEqual(days, round(15 * 0.039, 6))


class TestHtorAccrualPlanResolveUnchanged(TransactionCase):
    """Company-specific plan selection must remain unchanged after start-date fix."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Plan = cls.env['hr.leave.accrual.plan']
        if 'company_id' not in Plan._fields:
            return
        Company = cls.env['res.company']
        cls.co_a = Company.create({'name': 'HTOR AccrualStart Co A'})
        cls.co_b = Company.create({'name': 'HTOR AccrualStart Co B'})
        cls.plan_a = Plan.create({
            'name': 'Annual Leave Monthly Accrual Start A',
            'company_id': cls.co_a.id,
        })
        cls.plan_b = Plan.create({
            'name': 'Annual Leave Monthly Accrual Start B',
            'company_id': cls.co_b.id,
        })
        cls.emp_a = cls.env['hr.employee'].create({
            'name': 'HTOR AccrualStart Emp A',
            'company_id': cls.co_a.id,
        })
        cls.htor_run = cls.env['htor.run'].create({
            'date_from': '2026-08-01',
            'date_to': '2026-11-30',
            'company_id': cls.co_a.id,
        })
        cls.line_a = cls.env['htor.employee'].create({
            'run_id': cls.htor_run.id,
            'employee_id': cls.emp_a.id,
        })

    def test_company_plan_selection_unchanged(self):
        Plan = self.env['hr.leave.accrual.plan']
        if 'company_id' not in Plan._fields:
            self.skipTest('plan.company_id missing')
        types = self.env['pfr.settlement'].leave_types(self.co_a)
        plan, alloc = self.line_a._htor_resolve_accrual_plan(self.emp_a, types)
        self.assertEqual(plan, self.plan_a)
        self.assertFalse(alloc)
        self.assertNotEqual(plan, self.plan_b)

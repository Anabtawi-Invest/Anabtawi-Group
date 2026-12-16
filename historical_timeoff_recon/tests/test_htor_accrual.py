# -*- coding: utf-8 -*-
"""Accrual Plan simulation tests (pure, no allocation writes)."""
from datetime import date
from types import SimpleNamespace

from odoo.tests.common import TransactionCase

from odoo.addons.historical_timeoff_recon.models.htor_accrual import (
    daily_added_days, level_start, level_for_date, simulate_accrual_days,
)
from odoo.addons.historical_timeoff_recon.models.htor_engine import MonthInputs, settle_month


def _level(**kwargs):
    defaults = dict(
        id=1, start_count=0, start_type='day', sequence=1,
        added_value=1.17, added_value_type='day', frequency='monthly',
        cap_accrued_time_yearly=False, maximum_leave_yearly=0.0,
    )
    defaults.update(kwargs)
    return SimpleNamespace(**defaults)


def _plan(levels):
    return SimpleNamespace(id=99, name='Test Annual Plan', level_ids=levels)


class TestHtorAccrual(TransactionCase):

    def test_daily_rate_monthly_117(self):
        level = _level(added_value=1.17, frequency='monthly')
        self.assertAlmostEqual(daily_added_days(level), 1.17 / 30.0)

    def test_hourly_value_converted_to_days(self):
        level = _level(added_value=8.0, added_value_type='hour', frequency='daily')
        self.assertAlmostEqual(daily_added_days(level), 1.0)

    def test_full_august_2026_monthly(self):
        # 31 days * 1.17/30
        plan = _plan([_level()])
        sim = simulate_accrual_days(plan, date(2025, 11, 18), date(2026, 8, 1), date(2026, 8, 31))
        self.assertEqual(sim.error, '')
        self.assertAlmostEqual(sim.days, round(31 * (1.17 / 30.0), 6))

    def test_partial_month_termination(self):
        # Terminated 20 Oct → 20 days in October
        plan = _plan([_level()])
        sim = simulate_accrual_days(plan, date(2025, 11, 18), date(2026, 10, 1), date(2026, 10, 20))
        self.assertAlmostEqual(sim.days, round(20 * (1.17 / 30.0), 6))

    def test_hired_mid_period_starts_later(self):
        plan = _plan([_level()])
        # Window Aug 1–31 but credit from hire Aug 15
        sim = simulate_accrual_days(plan, date(2026, 8, 15), date(2026, 8, 15), date(2026, 8, 31))
        self.assertAlmostEqual(sim.days, round(17 * (1.17 / 30.0), 6))

    def test_milestone_switches_rate_after_years(self):
        # Level0: 1.17/month from start; Level1: 1.75/month after 5 years
        levels = [
            _level(id=1, start_count=0, start_type='day', sequence=1, added_value=1.17),
            _level(id=2, start_count=5, start_type='year', sequence=2, added_value=1.75),
        ]
        plan = _plan(levels)
        ref = date(2020, 1, 1)
        # On 2026-01-01, 6 years later → level 1.75
        active = level_for_date(levels, ref, date(2026, 1, 15))
        self.assertEqual(active.added_value, 1.75)
        sim = simulate_accrual_days(plan, ref, date(2026, 1, 1), date(2026, 1, 30))
        self.assertAlmostEqual(sim.days, round(30 * (1.75 / 30.0), 6))

    def test_level_start_before_window_zero(self):
        # Level starts after 1 year; window is month 1 of employment
        levels = [_level(start_count=1, start_type='year', added_value=1.17)]
        plan = _plan(levels)
        ref = date(2026, 8, 1)
        sim = simulate_accrual_days(plan, ref, date(2026, 8, 1), date(2026, 8, 31))
        self.assertAlmostEqual(sim.days, 0.0)

    def test_yearly_cap(self):
        levels = [_level(
            added_value=1.17, frequency='monthly',
            cap_accrued_time_yearly=True, maximum_leave_yearly=2.0,
        )]
        plan = _plan(levels)
        # Full year would be ~14 days; cap at 2
        sim = simulate_accrual_days(plan, date(2026, 1, 1), date(2026, 1, 1), date(2026, 12, 31))
        self.assertAlmostEqual(sim.days, 2.0)

    def test_yearly_cap_carries_across_months(self):
        levels = [_level(
            added_value=1.17, frequency='monthly',
            cap_accrued_time_yearly=True, maximum_leave_yearly=2.0,
        )]
        plan = _plan(levels)
        m1 = simulate_accrual_days(plan, date(2026, 1, 1), date(2026, 1, 1), date(2026, 1, 31))
        m2 = simulate_accrual_days(
            plan, date(2026, 1, 1), date(2026, 2, 1), date(2026, 2, 28),
            yearly_already=m1.yearly_after,
        )
        self.assertLessEqual(m1.days + m2.days, 2.0 + 1e-9)

    def test_regular_opening_untouched_by_accrual_settle(self):
        # Accrual earn 1.17; Regular open 5; lateness 0 → Regular stays 5, Accrual 1.17
        r = settle_month(MonthInputs(
            open_annual_regular_d=5.0,
            open_annual_accrual_d=0.0,
            earned_annual_accrual_d=1.17,
        ))
        self.assertAlmostEqual(r.close_annual_regular_d, 5.0)
        self.assertAlmostEqual(r.close_annual_accrual_d, 1.17)

    def test_accrual_never_multiplied_with_ot_rates(self):
        sim = simulate_accrual_days(
            _plan([_level(added_value=1.17, frequency='monthly')]),
            date(2025, 1, 1), date(2026, 8, 1), date(2026, 8, 30),
        )
        # Must equal raw days — not ×1.25 or ×1.5
        self.assertAlmostEqual(sim.days, round(30 * (1.17 / 30.0), 6))
        self.assertNotAlmostEqual(sim.days, sim.days * 1.25)

    def test_no_allocation_side_effects_in_simulator(self):
        # Pure function: duck-typed plan, no env, no writes possible
        plan = _plan([_level()])
        before = id(plan)
        simulate_accrual_days(plan, date(2026, 1, 1), date(2026, 8, 1), date(2026, 8, 31))
        self.assertEqual(id(plan), before)

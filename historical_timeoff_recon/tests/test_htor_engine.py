# -*- coding: utf-8 -*-
"""Pure engine tests — no payslip / ORM writes."""
from odoo.tests.common import TransactionCase

from odoo.addons.historical_timeoff_recon.models.htor_engine import (
    MonthInputs, settle_month, net_correction, weight_extra_earned, weight_pto_earned,
)
from odoo.addons.historical_timeoff_recon.models.htor_constants import OT_RATE, PH_RATE


class TestHtorEngine(TransactionCase):

    def test_extra_opening_not_multiplied(self):
        # open 10 + earn raw 8 → available uses weight only on earned
        earned = weight_extra_earned(8.0)
        self.assertAlmostEqual(earned, 8.0 * OT_RATE)
        r = settle_month(MonthInputs(open_extra_h=10.0, earned_extra_h=earned, lateness_h=0.0))
        self.assertAlmostEqual(r.close_extra_h, 10.0 + earned)

    def test_extra_earned_weighted_once(self):
        self.assertAlmostEqual(weight_extra_earned(8.0), 10.0)

    def test_pto_opening_not_multiplied(self):
        earned = weight_pto_earned(8.0)
        r = settle_month(MonthInputs(open_pto_h=10.0, earned_pto_h=earned))
        self.assertAlmostEqual(r.close_pto_h, 10.0 + earned)

    def test_pto_earned_weighted_once(self):
        self.assertAlmostEqual(weight_pto_earned(8.0), 8.0 * PH_RATE)

    def test_annual_regular_never_multiplied(self):
        r = settle_month(MonthInputs(
            open_annual_regular_d=5.0,
            earned_extra_h=0.0,
            lateness_h=0.0,
        ))
        self.assertAlmostEqual(r.close_annual_regular_d, 5.0)

    def test_annual_accrual_never_multiplied(self):
        r = settle_month(MonthInputs(
            open_annual_accrual_d=0.0,
            earned_annual_accrual_d=1.17,
        ))
        self.assertAlmostEqual(r.close_annual_accrual_d, 1.17)

    def test_carry_forward_not_remultiplied(self):
        # Month1 close becomes month2 open without ×1.25 again
        m1 = settle_month(MonthInputs(open_extra_h=10.0, earned_extra_h=weight_extra_earned(8.0)))
        m2 = settle_month(MonthInputs(open_extra_h=m1.close_extra_h, earned_extra_h=0.0, lateness_h=5.0))
        self.assertAlmostEqual(m2.covered_extra_h, 5.0)
        self.assertAlmostEqual(m2.close_extra_h, m1.close_extra_h - 5.0)

    def test_settlement_priority_extra_pto_annual(self):
        r = settle_month(MonthInputs(
            open_extra_h=2.0,
            open_pto_h=2.0,
            open_annual_regular_d=1.0,  # 8h
            lateness_h=12.0,
        ))
        self.assertAlmostEqual(r.covered_extra_h, 2.0)
        self.assertAlmostEqual(r.covered_pto_h, 2.0)
        self.assertAlmostEqual(r.covered_annual_regular_d, 1.0)
        self.assertAlmostEqual(r.expected_cash_h, 0.0)

    def test_september_cannot_cover_august(self):
        aug = settle_month(MonthInputs(open_extra_h=0.0, earned_extra_h=0.0, lateness_h=8.0))
        self.assertAlmostEqual(aug.expected_cash_h, 8.0)
        sep = settle_month(MonthInputs(
            open_extra_h=aug.close_extra_h,
            earned_extra_h=weight_extra_earned(10.0),
            lateness_h=0.0,
        ))
        # September earnings stay in September — August cash already settled
        self.assertAlmostEqual(aug.expected_cash_h, 8.0)
        self.assertGreater(sep.close_extra_h, 0.0)

    def test_regular_first_leave_take(self):
        r = settle_month(MonthInputs(
            open_annual_regular_d=2.0,
            open_annual_accrual_d=0.0,
            earned_annual_accrual_d=3.0,
            annual_leave_taken_d=4.0,
        ))
        self.assertAlmostEqual(r.leave_annual_regular_d, 2.0)
        self.assertAlmostEqual(r.leave_annual_accrual_d, 2.0)
        self.assertAlmostEqual(r.close_annual_regular_d, 0.0)
        self.assertAlmostEqual(r.close_annual_accrual_d, 1.0)

    def test_regular_first_lateness_annual(self):
        r = settle_month(MonthInputs(
            open_annual_regular_d=1.0,
            earned_annual_accrual_d=1.0,
            lateness_h=12.0,  # 1.5 days
        ))
        self.assertAlmostEqual(r.covered_annual_regular_d, 1.0)
        self.assertAlmostEqual(r.covered_annual_accrual_d, 0.5)
        self.assertAlmostEqual(r.expected_cash_h, 0.0)

    def test_compensation_folded_once(self):
        r = settle_month(MonthInputs(
            open_extra_h=0.0,
            lateness_h=8.0,
            actual_cash_deduction_h=8.0,
            wage=240.0,
        ))
        # expected cash 8, actual 8 → no over-deduction
        self.assertAlmostEqual(r.comp_extra_h, 0.0)
        # over-deduction case: actual 10 when expected 8
        r2 = settle_month(MonthInputs(
            open_extra_h=0.0,
            lateness_h=8.0,
            actual_cash_deduction_h=10.0,
            wage=240.0,
        ))
        self.assertAlmostEqual(r2.expected_cash_h, 8.0)
        self.assertAlmostEqual(r2.comp_extra_h, 2.0)
        self.assertAlmostEqual(r2.close_extra_h, 2.0)
        # net_correction must not add compensation again
        corr = net_correction(r2.close_extra_h, 0.0)
        self.assertAlmostEqual(corr, 2.0)

    def test_spec_example_extra_available(self):
        # Opening 10 + earned 8×1.25 = 20
        earned = weight_extra_earned(8.0)
        r = settle_month(MonthInputs(open_extra_h=10.0, earned_extra_h=earned))
        self.assertAlmostEqual(r.close_extra_h, 20.0)
        # Incorrect pattern would be (10+8)*1.25 = 22.5
        self.assertNotAlmostEqual(r.close_extra_h, 22.5)

    def test_approved_excel_openings_never_reweighted(self):
        """Excel Extra/PTO openings are already weighted; settle_month must not × again."""
        # Pretend Excel already stored weighted hours (days×8 only at import).
        open_extra_weighted = 80.0   # e.g. 10 weighted days × 8
        open_pto_weighted = 120.0    # e.g. 15 weighted days × 8
        r = settle_month(MonthInputs(
            open_extra_h=open_extra_weighted,
            open_pto_h=open_pto_weighted,
            earned_extra_h=0.0,
            earned_pto_h=0.0,
        ))
        self.assertAlmostEqual(r.close_extra_h, open_extra_weighted)
        self.assertAlmostEqual(r.close_pto_h, open_pto_weighted)
        # Wrong: re-apply rates to openings
        self.assertNotAlmostEqual(r.close_extra_h, open_extra_weighted * OT_RATE)
        self.assertNotAlmostEqual(r.close_pto_h, open_pto_weighted * PH_RATE)

    def test_monthly_earned_rates_locked(self):
        self.assertEqual(OT_RATE, 1.25)
        self.assertEqual(PH_RATE, 1.5)
        self.assertAlmostEqual(weight_extra_earned(8.0), 10.0)
        self.assertAlmostEqual(weight_pto_earned(8.0), 12.0)

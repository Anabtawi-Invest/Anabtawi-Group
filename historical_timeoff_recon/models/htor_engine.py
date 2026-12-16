# -*- coding: utf-8 -*-
"""Pure monthly settlement math for HTOR.

No ORM writes. Callers supply openings, earnings, lateness, leave takes, and
optional actual cash-deduction hours. Compensation is folded into closings once.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .htor_constants import DAILY_HOURS, HOURLY_DIVISOR


@dataclass
class MonthInputs:
    """All figures for one employee-month (hours unless noted)."""
    open_extra_h: float = 0.0
    open_pto_h: float = 0.0
    open_annual_regular_d: float = 0.0
    open_annual_accrual_d: float = 0.0
    # Already weighted month earnings (Extra×1.25 / PTO×1.5 applied only here upstream)
    earned_extra_h: float = 0.0
    earned_pto_h: float = 0.0
    earned_annual_accrual_d: float = 0.0
    # Gross lateness hours this month
    lateness_h: float = 0.0
    # Approved Annual leave take this month (days), excluding Lateness Settlement
    annual_leave_taken_d: float = 0.0
    # Actual DED_UNDERTIME hours from historical payslip (read-only)
    actual_cash_deduction_h: float = 0.0
    wage: float = 0.0


@dataclass
class MonthResult:
    open_extra_h: float = 0.0
    open_pto_h: float = 0.0
    open_annual_regular_d: float = 0.0
    open_annual_accrual_d: float = 0.0
    earned_extra_h: float = 0.0
    earned_pto_h: float = 0.0
    earned_annual_accrual_d: float = 0.0
    lateness_h: float = 0.0
    covered_extra_h: float = 0.0
    covered_pto_h: float = 0.0
    covered_annual_regular_d: float = 0.0
    covered_annual_accrual_d: float = 0.0
    leave_annual_regular_d: float = 0.0
    leave_annual_accrual_d: float = 0.0
    expected_cash_h: float = 0.0
    actual_cash_h: float = 0.0
    expected_cash_amount: float = 0.0
    actual_cash_amount: float = 0.0
    comp_extra_h: float = 0.0
    comp_pto_h: float = 0.0
    comp_annual_regular_d: float = 0.0
    comp_annual_accrual_d: float = 0.0
    close_extra_h: float = 0.0
    close_pto_h: float = 0.0
    close_annual_regular_d: float = 0.0
    close_annual_accrual_d: float = 0.0
    notes: list = field(default_factory=list)


def _r(value, ndigits=6):
    return round(float(value or 0.0), ndigits)


def _cash_amount(hours, wage):
    if not wage or hours <= 0:
        return 0.0
    return _r(min(hours * wage / HOURLY_DIVISOR, wage), 3)


def _draw_regular_first(days_needed, regular_avail, accrual_avail):
    """Consume Regular first, then Accrual. Returns (from_regular, from_accrual)."""
    need = max(0.0, float(days_needed or 0.0))
    reg = min(need, max(0.0, float(regular_avail or 0.0)))
    need -= reg
    acc = min(need, max(0.0, float(accrual_avail or 0.0)))
    return _r(reg), _r(acc)


def settle_month(inp: MonthInputs) -> MonthResult:
    """Apply one month of HTOR settlement.

    Extra/PTO: available = opening + earned (earned already weighted upstream).
    No multiply on openings or carry. Annual never multiplied.
    Settlement Extra → PTO → Annual (Regular then Accrual) → cash.
    Compensation credits the bank that should have covered; folded into closing only.
    """
    res = MonthResult(
        open_extra_h=_r(inp.open_extra_h),
        open_pto_h=_r(inp.open_pto_h),
        open_annual_regular_d=_r(inp.open_annual_regular_d),
        open_annual_accrual_d=_r(inp.open_annual_accrual_d),
        earned_extra_h=_r(inp.earned_extra_h),
        earned_pto_h=_r(inp.earned_pto_h),
        earned_annual_accrual_d=_r(inp.earned_annual_accrual_d),
        lateness_h=_r(inp.lateness_h),
        actual_cash_h=_r(inp.actual_cash_deduction_h),
    )

    e_avail = res.open_extra_h + res.earned_extra_h
    p_avail = res.open_pto_h + res.earned_pto_h
    r_avail = res.open_annual_regular_d
    a_avail = res.open_annual_accrual_d + res.earned_annual_accrual_d

    # 1) Real Annual leave take (Regular first)
    leave_r, leave_a = _draw_regular_first(inp.annual_leave_taken_d, r_avail, a_avail)
    res.leave_annual_regular_d = leave_r
    res.leave_annual_accrual_d = leave_a
    r_avail = _r(r_avail - leave_r)
    a_avail = _r(a_avail - leave_a)

    # 2) Lateness settlement Extra → PTO → Annual → cash
    late = res.lateness_h
    c_e = min(late, max(0.0, e_avail))
    late = _r(late - c_e)
    c_p = min(late, max(0.0, p_avail))
    late = _r(late - c_p)

    need_d = late / DAILY_HOURS if late > 0 else 0.0
    c_r, c_a = _draw_regular_first(need_d, r_avail, a_avail)
    late = _r(max(0.0, (need_d - c_r - c_a) * DAILY_HOURS))

    res.covered_extra_h = _r(c_e)
    res.covered_pto_h = _r(c_p)
    res.covered_annual_regular_d = _r(c_r)
    res.covered_annual_accrual_d = _r(c_a)

    e_close = _r(e_avail - c_e)
    p_close = _r(p_avail - c_p)
    r_close = _r(r_avail - c_r)
    a_close = _r(a_avail - c_a)

    res.expected_cash_h = late
    res.expected_cash_amount = _cash_amount(late, inp.wage)
    res.actual_cash_amount = _cash_amount(res.actual_cash_h, inp.wage)

    # 3) Compensation: over-deduction → credit Extra → PTO → Annual Regular → Accrual
    # Folded into closing only; never added again in net_correction.
    over_h = _r(max(0.0, res.actual_cash_h - res.expected_cash_h))
    if over_h > 0.01:
        rem = over_h
        # Attribute full shortfall to Extra first (settlement priority). Future: split
        # across banks when richer prior-capacity data is available on the month line.
        res.comp_extra_h = _r(rem)
        e_close = _r(e_close + res.comp_extra_h)
        res.notes.append('compensation_folded_into_closing')

    res.close_extra_h = e_close
    res.close_pto_h = p_close
    res.close_annual_regular_d = r_close
    res.close_annual_accrual_d = a_close
    return res


def net_correction(reconstructed_end, odoo_actual):
    """Final correction: reconstructed_end - odoo_actual (compensation already inside reconstructed)."""
    return _r(float(reconstructed_end or 0.0) - float(odoo_actual or 0.0))


def weight_extra_earned(raw_hours):
    """Apply ×1.25 once to current-month raw Extra earned only."""
    from .htor_constants import OT_RATE
    return _r(float(raw_hours or 0.0) * OT_RATE)


def weight_pto_earned(raw_hours):
    """Apply ×1.5 once to current-month raw PTO earned only."""
    from .htor_constants import PH_RATE
    return _r(float(raw_hours or 0.0) * PH_RATE)

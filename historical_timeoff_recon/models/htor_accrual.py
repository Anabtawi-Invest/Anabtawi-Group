# -*- coding: utf-8 -*-
"""Read-only Accrual Plan simulation for HTOR.

Computes Annual Leave *Accrual* days for a date range from an Odoo Accrual Plan
without creating or writing hr.leave.allocation records.

Approach (aligned with leave_balance_recon._compute_accrued_days):
- Resolve the active plan level for each calendar day via milestone reference date.
- Convert level frequency + added_value into a per-day day amount.
- Apply yearly caps when configured on the level.
- Sum only days inside [date_from, date_to] (natural partial-month / termination prorata).

Regular Opening Balance is never touched here.
"""
from __future__ import annotations

import calendar
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta

from .htor_constants import DAILY_HOURS


def _add_years(d, years):
    try:
        return d.replace(year=d.year + years)
    except ValueError:
        # 29 Feb → 28 Feb
        return d.replace(year=d.year + years, day=28)


def _add_months(d, months):
    m0 = d.month - 1 + months
    y = d.year + m0 // 12
    m = m0 % 12 + 1
    last = calendar.monthrange(y, m)[1]
    return date(y, m, min(d.day, last))


@dataclass
class AccrualSimResult:
    days: float = 0.0
    plan_id: int | None = None
    plan_name: str = ''
    ref_date: date | None = None
    credit_from: date | None = None
    credit_to: date | None = None
    level_trace: list | None = None
    yearly_after: dict | None = None
    error: str = ''


def level_start(ref_date, level):
    """Calendar date when this plan level becomes active."""
    count = int(getattr(level, 'start_count', 0) or 0)
    start_type = (getattr(level, 'start_type', None) or 'year').lower()
    if not count:
        return ref_date
    if start_type.startswith('year'):
        return _add_years(ref_date, count)
    if start_type.startswith('month'):
        return _add_months(ref_date, count)
    if start_type.startswith('day'):
        return ref_date + timedelta(days=count)
    return _add_years(ref_date, count)


def daily_added_days(level):
    """Convert level frequency/value into a per-calendar-day amount (in days)."""
    value = float(getattr(level, 'added_value', 0.0) or 0.0)
    if value <= 0:
        return 0.0
    vtype = (getattr(level, 'added_value_type', None) or 'day').lower()
    if vtype.startswith('hour'):
        value = value / DAILY_HOURS
    freq = (getattr(level, 'frequency', None) or 'daily').lower()
    if freq in ('hourly', 'hour'):
        return value
    if freq in ('daily', 'day'):
        return value
    if freq in ('weekly', 'week'):
        return value / 7.0
    if freq in ('bimonthly',):
        return value / 15.0  # twice a month ≈ every 15 days
    if freq in ('monthly', 'month'):
        return value / 30.0
    if freq in ('biyearly',):
        return value / 182.5
    if freq in ('yearly', 'year', 'annually'):
        return value / 365.0
    return value


def level_for_date(levels, ref_date, on_date):
    """Active level on on_date (levels sorted by start)."""
    active = levels[0] if levels else None
    for level in levels:
        if on_date >= level_start(ref_date, level):
            active = level
        else:
            break
    return active


def simulate_accrual_days(plan, ref_date, date_from, date_to, yearly_already=None):
    """Sum accrual days in [date_from, date_to] inclusive.

    :param plan: hr.leave.accrual.plan browse (or duck-typed with level_ids)
    :param ref_date: milestone reference (contract/allocation start)
    :param date_from/date_to: credit window (already capped by hire/term/run)
    :param yearly_already: optional {year: days} already accrued earlier in the run
    :return: AccrualSimResult
    """
    result = AccrualSimResult(
        plan_id=getattr(plan, 'id', None),
        plan_name=getattr(plan, 'name', '') or '',
        ref_date=ref_date,
        credit_from=date_from,
        credit_to=date_to,
        level_trace=[],
    )
    if not plan or not date_from or not date_to or date_from > date_to:
        result.error = 'invalid_window'
        return result
    if not ref_date:
        result.error = 'missing_ref_date'
        return result

    raw_levels = getattr(plan, 'level_ids', None) or []
    if hasattr(raw_levels, 'sorted'):
        levels = raw_levels.sorted(lambda l: (l.start_count or 0, l.sequence or 0, l.id))
    else:
        levels = sorted(list(raw_levels), key=lambda l: (
            getattr(l, 'start_count', 0) or 0,
            getattr(l, 'sequence', 0) or 0,
            getattr(l, 'id', 0) or 0,
        ))
    if not levels:
        result.error = 'no_levels'
        return result

    # Accrual cannot start before first level becomes active
    first_start = level_start(ref_date, levels[0])
    credit_from = max(date_from, first_start)
    if credit_from > date_to:
        result.credit_from = credit_from
        result.days = 0.0
        return result

    yearly = defaultdict(float, yearly_already or {})
    total = 0.0
    day = credit_from
    while day <= date_to:
        level = level_for_date(levels, ref_date, day)
        if not level:
            day += timedelta(days=1)
            continue
        add = daily_added_days(level)
        if add <= 0:
            day += timedelta(days=1)
            continue
        if getattr(level, 'cap_accrued_time_yearly', False):
            cap = float(getattr(level, 'maximum_leave_yearly', 0.0) or 0.0)
            vtype = (getattr(level, 'added_value_type', None) or 'day').lower()
            if vtype.startswith('hour'):
                cap = cap / DAILY_HOURS
            if cap > 0:
                remaining_cap = max(0.0, cap - yearly[day.year])
                add = min(add, remaining_cap)
        if add > 0:
            yearly[day.year] += add
            total += add
        day += timedelta(days=1)

    result.credit_from = credit_from
    result.days = round(total, 6)
    result.yearly_after = {y: round(v, 6) for y, v in yearly.items()}
    result.level_trace = [
        {
            'level_id': getattr(l, 'id', None),
            'start_count': getattr(l, 'start_count', None),
            'start_type': getattr(l, 'start_type', None),
            'added_value': getattr(l, 'added_value', None),
            'frequency': getattr(l, 'frequency', None),
            'level_start': str(level_start(ref_date, l)),
        }
        for l in levels
    ]
    return result


def resolve_milestone_ref_date(employee, allocation=None, plan=None, fallback=None):
    """Resolve milestone reference date (mirrors hr_enhancement_plan when possible)."""
    if allocation and hasattr(allocation, '_get_accrual_reference_date'):
        try:
            return allocation._get_accrual_reference_date()
        except Exception:
            pass

    milestone = 'allocation'
    if plan and hasattr(plan, 'milestone_reference'):
        milestone = plan.milestone_reference or 'allocation'

    alloc_start = allocation.date_from if allocation and allocation.date_from else fallback

    if milestone == 'group_first_contract' and hasattr(employee, '_get_group_first_contract_date'):
        group_start = employee.sudo()._get_group_first_contract_date()
        return group_start or alloc_start or fallback

    if milestone == 'contract' or milestone != 'allocation':
        if hasattr(employee, '_get_contract_dates'):
            try:
                contract_start, _ = employee.sudo()._get_contract_dates(alloc_start or fallback)
                if contract_start:
                    return contract_start
            except Exception:
                pass
        if hasattr(employee, '_get_all_contract_dates'):
            try:
                periods = employee.sudo()._get_all_contract_dates() or []
                starts = [p[0] for p in periods if p and p[0]]
                if starts:
                    return min(starts)
            except Exception:
                pass

    for fname in ('first_contract_date', 'contract_date_start', 'joining_date', 'hire_date'):
        if fname in employee._fields and employee[fname]:
            return employee[fname]

    version = getattr(employee, 'version_id', False)
    if version:
        for fname in ('contract_date_start', 'date_start', 'date_version'):
            if fname in version._fields and version[fname]:
                return version[fname]

    return alloc_start or fallback

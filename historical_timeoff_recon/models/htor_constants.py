# -*- coding: utf-8 -*-
"""Shared constants for Historical Time-Off Reconciliation.

Locked business rules (HR sign-off — Book_all_PTO_x1.5.xlsx approved source):
1. Extra Hours opening: already weighted ×1.25 in Excel. Import days→hours ×8 only.
   Never apply ×1.25 again to openings/carry-forward.
2. PTO opening: already weighted ×1.5 in Excel. Import days→hours ×8 only.
   Never apply ×1.5 again to openings/carry-forward.
3. Annual Regular opening: Excel days as-is. No OT/PH weighting.
4. Monthly Extra earned: apply ×1.25 once (via overtime_hours / weight_extra_earned).
5. Monthly PTO earned: apply ×1.5 once (via overtime_hours / weight_pto_earned).
6. Annual Accrual: never apply ×1.25 or ×1.5.
Also: Annual consumption Regular-first; settlement Extra→PTO→Annual→cash;
payslips are never written.
"""

DAILY_HOURS = 8.0
OT_RATE = 1.25
PH_RATE = 1.5
HOURLY_DIVISOR = 240.0

# Allocation name prefixes excluded from reconstruction *inputs* only.
EXCLUDED_ALLOC_NAME_PREFIXES = (
    'Extra Hours Reconciliation:',
    'Paid Time Off Reconciliation:',
    'Manual Fix',
    'Historical Timeoff Recon',
    'HTOR',
)

EXCLUDED_LEAVE_NAME_SUBSTRINGS = (
    'Lateness Settlement',
)

ALLOC_NAME_PREFIX = 'Historical Timeoff Recon'

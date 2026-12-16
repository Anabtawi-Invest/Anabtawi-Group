# Historical Time-Off Reconciliation (HTOR)

Rebuild Extra Hours, PTO, and Annual Leave balances over a date range from trusted sources. Corrections are Time Off allocations only — **historical payslips are never modified**.

## Locked rules

- Extra ×1.25 / PTO ×1.5 only on **current-month earned** hours
- Never multiply openings, carry-forward, or Annual Regular/Accrual
- Annual consume: **Regular first, then Accrual**
- Settlement: Extra → PTO → Annual → cash
- `net_correction = reconstructed_end - odoo_actual` (compensation already inside reconstructed)
- Termination cutoff: `employee.departure_date` then fallbacks

## Install

Apps → Historical Time-Off Reconciliation (depends on `payroll_fix_recon`).

## Tests

```bash
odoo-bin -d <db> -i historical_timeoff_recon --test-enable --stop-after-init -u historical_timeoff_recon
```

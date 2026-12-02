# Payroll Extra Hours Provision (`payroll_extra_hours_provision`)

Separate module on top of `payroll_fix_recon`. Accrues banked Extra Hours as a monthly
accounting provision so finance can track the liability before termination.

## Accounting

After payslip **confirm** (and Extra Hours reconciliation sync):

```text
liability = remaining_extra_hours_balance × 1.25 × (wage / 240)
delta     = liability − previously provisioned amount
```

- `delta > 0` → Dr OT Expense / Cr OT Provision  
- `delta < 0` → Dr OT Provision / Cr OT Expense  
- Payslip cancel → reverse or delete that journal entry  

On termination, `TERM_EXTRA` should debit the **OT Provision** account (synced from Payroll
Settings when you save the provision account) so payment is:

```text
Dr OT Provision
Cr Cash / Payable
```

## Setup

1. Install `payroll_fix_recon`, then this module.
2. Payroll → Configuration → Settings → **Extra Hours OT Provision Accounting**
   - Journal (general)
   - OT Expense account
   - OT Provision account
   - Auto-post (default on)

## Tracking

**Payroll → Reporting → Extra Hours Provisions** — one row per employee / month with
hours, delta, full liability, journal entry, and status. Employee form has a smart button.

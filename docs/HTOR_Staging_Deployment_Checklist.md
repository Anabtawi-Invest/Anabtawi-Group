# HTOR Staging Deployment Checklist

Module: `historical_timeoff_recon` **19.0.1.2.1**  
Approved Excel: `Book_all_PTO_x1.5.xlsx`  
Scope: Preview only — **no Apply**, no allocation/payslip writes.

Verified against DB `anabtawi` on `172.20.19.10` (Production-derived copy used as Staging proxy) on **2026-12-16**. Readiness script: read-only + `cr.rollback()`; allocation/payslip delta **0**.

---

## Verification summary (seven items)

| # | Check | Result | Notes |
|---|---|---|---|
| 1 | Module dependencies available | **PASS** (with upgrade gap) | Core deps installed. Deploy target HTOR **19.0.1.2.1** (DB has **19.0.1.2.0**). Upgrade PFR from **19.0.1.4.7** → repo **19.0.1.5.7** before Staging cutover. |
| 2 | Accrual plans — four companies | **PASS** | All four companies have company-scoped Annual Monthly plans; resolver smoke: same-company plans, no cross-company. |
| 3 | No hardcoded DB IDs / dev refs | **PASS** | Static scan of non-test HTOR code: clean. |
| 4 | `payroll_fix_recon` logic compatible | **PASS with caveat** | Required APIs present. `balance_hours(target_date=…)` **missing** on 1.4.7; HTOR falls back via `TypeError` (current-date balances). Upgrade PFR for as-of correctness. |
| 5 | Security groups / access rights | **PASS** | User / Reviewer / Approver groups + access + multi-company record rules present. |
| 6 | Preview read-only | **PASS** | `payslip_writes: false`; Apply gated on `state == 'approved'`; readiness run wrote **0** allocations / **0** payslips. |
| 7 | Prod-derived data readable | **PASS** | 517 employees, 42 786 attendances Aug–Nov 2026, 3012 validated allocations, 1930 payslips, `name_arabic` on 515. |

**Overall:** Ready to deploy **after** upgrading `payroll_fix_recon` and `historical_timeoff_recon` to current repo versions. Do **not** Apply.

---

## Accrual plan map (verified)

| Company | `company_id` | Accrual plan | Plan id |
|---|---|---|---|
| Anabtawi invest | 1 | Annual Leave Monthly Accrual invest company | 5 |
| AL Hadaf | 2 | Annual Leave Monthly Accrual al hadaf company | 3 |
| نجيب ذوابي وشركاه (Najeeb) | 3 | Annual Leave Monthly Accrual najeeb company | 1 |
| United | 42 | Annual Leave Monthly Accrual united company | 4 |

Resolver smoke (one active employee each): plan company = employee company; no silent cross-company fallback.

---

## A. Pre-flight (before installing on Staging)

### A1. Code package
- [x] Deploy current `historical_timeoff_recon` tree (include `wizard/`, `views/htor_exception_review_views.xml`, tests optional).
- [ ] Confirm `payroll_fix_recon` on Staging is ≥ API set HTOR uses — **upgrade to 19.0.1.5.7** (Staging proxy still on 19.0.1.4.7).
- [x] Confirm Python package `openpyxl` is installed (**3.1.2**).
- [x] Confirm soft dependency for Arabic matching: `anabtawi_employee_profile` installed (`hr.employee.name_arabic`).

### A2. Dependency chain
| Module | Required? | Staging proxy state |
|---|---|---|
| `hr` | Yes | installed 19.0.1.1 |
| `hr_holidays` | Yes | installed 19.0.1.6 |
| `hr_payroll` | Yes | installed 19.0.1.0 |
| `payroll_fix_recon` | Yes | installed **19.0.1.4.7** → upgrade to **19.0.1.5.7** |
| `hr_attendance` | Via PFR | installed 19.0.2.0 |
| `hr_work_entry` | Via PFR | installed 19.0.1.0 |
| `anabtawi_employee_profile` | Via PFR + matching | installed 19.0.1.0.0 |
| `employee_salary_payment_method` | Via PFR | installed 19.0.1.0.0 |
| `historical_timeoff_recon` | Target | installed **19.0.1.2.0** → upgrade to **19.0.1.2.1** |
| `openpyxl` (Python) | Yes | 3.1.2 |

### A3. Static code guarantees (verified in repo + on VM addon tree)
- [x] No hardcoded DB IDs / hostnames / `htor_test` refs in non-test HTOR code.
- [x] Accrual plan resolve is **company-scoped** (`employee.company_id` only; no global fallback).
- [x] Excel openings: days × 8 only; Extra/PTO already weighted in approved file; never re-apply ×1.25/×1.5 on openings.
- [x] `action_apply_corrections` only when `state == 'approved'`.
- [x] Settings snapshot includes `payslip_writes: false`.

---

## B. Install / upgrade on Staging

1. [ ] Take Staging DB snapshot / backup.
2. [ ] Put current addons on Staging `addons_path` (sync `payroll_fix_recon` + `historical_timeoff_recon`).
3. [ ] Update Apps list.
4. [ ] Upgrade **`payroll_fix_recon`** first → **19.0.1.5.7**.
5. [ ] Upgrade **`historical_timeoff_recon`** → **19.0.1.2.1**.
6. [ ] Confirm module states = `installed` at those versions.
7. [ ] Restart / reload workers if required.
8. [ ] Re-run `htor_staging_readiness.py` with `DB=<staging>` — expect `balance_hours_target_date: true` and overall_pass.

**Do not** click Apply on any HTOR run.

---

## C. Post-install verification (read-only)

```bash
# On Staging host — set DB= to the Staging database name
PYTHONPATH=./odoo ./venv/bin/python /path/to/htor_staging_readiness.py
```

### C1. Dependencies
- [x] `hr`, `hr_holidays`, `hr_payroll`, `payroll_fix_recon`, `historical_timeoff_recon` = installed *(versions: see A2; upgrade still required)*
- [x] `openpyxl` importable
- [x] `anabtawi_employee_profile` installed

### C2. Accrual plans — four companies
- [x] Each of United / Invest / Najeeb / AL Hadaf has a company-owned Annual Monthly plan
- [x] Resolver smoke: sample employee resolves same-company plan (no cross-company)

### C3. Security
- [x] Groups exist: Reconciliation User / Reviewer / Approver
- [ ] Assign Staging test users to groups *(manual)*
- [ ] Menu visible: Time Off → Historical Time-Off Recon *(UI smoke after upgrade)*
- [x] Multi-company record rules on `htor.run` / `htor.employee`
- [x] Access rights present on all `htor.*` models + exception review wizard

### C4. Production-derived data readable
- [x] Employees readable; `name_arabic` present
- [x] Attendances present for Aug–Nov 2026
- [x] Validated leaves / allocations / work entries / payslips readable
- [x] Leave types Extra / PTO / Annual resolve via `pfr.settlement.leave_types(company)`

### C5. Preview read-only
- [x] Readiness run: allocation_delta=0, payslip_delta=0
- [x] Code: Apply requires `approved`; settings `payslip_writes: false`

---

## D. First Staging reconciliation run (after upgrade + checklist pass)

1. [ ] **Create a new** `htor.run` (do not reuse existing run IDs from anabtawi/htor_test).
2. [ ] Period: **2026-08-01 → 2026-11-30**.
3. [ ] Upload **`Book_all_PTO_x1.5.xlsx`** → Import → resolve ambiguous matches → Validate.
4. [ ] Confirm opening units: Extra/PTO days×8 only; Annual days; no re-weight.
5. [ ] **Preview Calculate** only.
6. [ ] Confirm HR review exceptions remain unresolved until Exception Review; unmatched stay on import lines.
7. [ ] Export / audit as needed.
8. [ ] **Stop. Do not Apply.**

---

## E. Rollback / safety

- [ ] Staging DB snapshot taken before module upgrade.
- [ ] HTOR writes only to `htor.*` until Apply; Apply creates Time Off allocations only (never payslips).
- [ ] If upgrade fails: restore snapshot.

---

## F. Sign-off

| Role | Name | Date | Result |
|---|---|---|---|
| Tech deploy | | | Pass / Fail — blocked until PFR+HTOR upgrade |
| HR preview reviewer | | | Pass / Fail |
| Approver (Apply later) | | | Deferred |

---

## Appendix — readiness artifact

- Report: `/home/odoo/odoo/logs/htor_staging_readiness.json` on VM (also local copy under `odoo19-vm/htor_staging_readiness.json`)
- Script: `htor_staging_readiness.py` (read-only; ends with `cr.rollback()`)
- `overall_pass: true` on current installed versions; **deploy still requires version upgrades** noted above

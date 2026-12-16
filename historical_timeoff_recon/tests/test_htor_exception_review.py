# -*- coding: utf-8 -*-
"""Exception review: logged overrides + single-employee recalc; no silent approve."""
from datetime import date

from odoo.exceptions import UserError
from odoo.tests.common import TransactionCase


class TestHtorExceptionReview(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.htor_run = cls.env['htor.run'].create({
            'date_from': '2026-08-01',
            'date_to': '2026-11-30',
            'company_id': cls.company.id,
            'state': 'calculated',
        })

    def _make_employee(self, name='Review Emp', company=None):
        return self.env['hr.employee'].create({
            'name': name,
            'company_id': (company or self.company).id,
        })

    def _make_line(self, emp, **extra):
        vals = {
            'run_id': self.htor_run.id,
            'employee_id': emp.id,
            'category': 'terminated',
        }
        vals.update(extra)
        return self.env['htor.employee'].create(vals)

    def _make_exception(self, line, code, message='needs review'):
        return self.env['htor.exception'].create({
            'run_id': self.htor_run.id,
            'employee_line_id': line.id,
            'code': code,
            'name': message,
            'blocking': False,
            'requires_review': True,
            'resolved': False,
        })

    def test_approve_blocked_while_review_pending(self):
        emp = self._make_employee('Pending Review Emp')
        line = self._make_line(emp)
        self._make_exception(line, 'term_date_mismatch')
        with self.assertRaises(UserError):
            self.htor_run.action_approve()

    def test_termination_override_logs_and_recalcs_one(self):
        emp = self._make_employee('Term Mismatch Emp')
        # Seed departure / contract mismatch on the line
        line = self._make_line(
            emp,
            departure_date_system=date(2026, 11, 18),
            termination_date=date(2026, 11, 18),
            contract_date_end=date(2026, 11, 1),
            term_date_mismatch=True,
            open_extra_h=0.0,
            open_pto_h=0.0,
            open_annual_regular_d=0.0,
        )
        other = self._make_line(
            self._make_employee('Other Emp Unchanged'),
            corr_extra_h=12.5,
            open_extra_h=0.0,
            open_pto_h=0.0,
            open_annual_regular_d=0.0,
        )
        other_corr = other.corr_extra_h
        exc = self._make_exception(line, 'term_date_mismatch')

        wiz = self.env['htor.exception.review.wizard'].create({
            'exception_id': exc.id,
            'run_id': self.htor_run.id,
            'employee_line_id': line.id,
            'code': 'term_date_mismatch',
            'confirmed_last_working_day': date(2026, 11, 1),
            'reason': 'HR confirmed contract end is last working day',
        })
        wiz.action_apply_decision()

        self.assertTrue(line.termination_override)
        self.assertEqual(line.termination_date, date(2026, 11, 1))
        overrides = line.override_ids.filtered(lambda o: o.field_name == 'termination_date')
        self.assertEqual(len(overrides), 1)
        self.assertEqual(overrides.new_value, '2026-11-01')
        self.assertIn('HR confirmed', overrides.reason)
        self.assertEqual(overrides.user_id, self.env.user)
        # Other employee untouched
        self.assertEqual(other.corr_extra_h, other_corr)
        # Run stays calculated (not invalidated to validated)
        self.assertEqual(self.htor_run.state, 'calculated')
        # Review exception for term must not remain unresolved
        pending = self.htor_run.exception_ids.filtered(
            lambda e: e.employee_line_id == line
            and e.code == 'term_date_mismatch'
            and e.requires_review
            and not e.resolved)
        self.assertFalse(pending)

    def test_identity_confirm_logs_override(self):
        emp = self._make_employee('Accounting Manager')
        line = self._make_line(emp)
        exc = self._make_exception(line, 'identity_confirmation')
        wiz = self.env['htor.exception.review.wizard'].create({
            'exception_id': exc.id,
            'run_id': self.htor_run.id,
            'employee_line_id': line.id,
            'code': 'identity_confirmation',
            'identity_decision': 'confirm',
            'reason': 'Verified real employee record',
        })
        wiz.action_apply_decision()
        self.assertTrue(line.identity_confirmed)
        self.assertFalse(line.identity_rejected)
        self.assertTrue(line.override_ids.filtered(lambda o: o.field_name == 'identity_confirmed'))

    def test_identity_reject_blocks_apply(self):
        emp = self._make_employee('Accounting Manager')
        line = self._make_line(emp)
        exc = self._make_exception(line, 'identity_confirmation')
        wiz = self.env['htor.exception.review.wizard'].create({
            'exception_id': exc.id,
            'run_id': self.htor_run.id,
            'employee_line_id': line.id,
            'code': 'identity_confirmation',
            'identity_decision': 'reject',
            'reason': 'Placeholder / unknown person',
        })
        wiz.action_apply_decision()
        self.assertTrue(line.identity_rejected)
        self.assertTrue(line.block_apply)
        blocking = self.htor_run.exception_ids.filtered(
            lambda e: e.employee_line_id == line and e.code == 'identity_rejected' and e.blocking)
        self.assertTrue(blocking)

    def test_plan_decision_sets_override_without_allocation_write(self):
        Plan = self.env['hr.leave.accrual.plan']
        if 'company_id' not in Plan._fields:
            self.skipTest('plan.company_id missing')
        Company = self.env['res.company']
        invest = Company.create({'name': 'HTOR Invest Co'})
        united = Company.create({'name': 'HTOR United Co'})
        plan_invest = Plan.create({
            'name': 'Annual Leave Monthly Accrual invest company',
            'company_id': invest.id,
        })
        plan_united = Plan.create({
            'name': 'Annual Leave Monthly Accrual United',
            'company_id': united.id,
        })
        emp = self.env['hr.employee'].create({
            'name': 'Plan Mismatch Emp',
            'company_id': invest.id,
        })
        line = self._make_line(
            emp,
            allocation_accrual_plan_id=plan_united.id,
            allocation_accrual_plan_company_id=united.id,
        )
        Alloc = self.env['hr.leave.allocation']
        alloc_before = Alloc.search_count([])
        exc = self._make_exception(line, 'accrual_plan_company_mismatch')
        wiz = self.env['htor.exception.review.wizard'].create({
            'exception_id': exc.id,
            'run_id': self.htor_run.id,
            'employee_line_id': line.id,
            'code': 'accrual_plan_company_mismatch',
            'plan_decision': 'use_employee_company_plan',
            'reason': 'Employee belongs to Invest; use Invest plan for simulation',
        })
        wiz.action_apply_decision()
        self.assertEqual(line.accrual_plan_override_id, plan_invest)
        self.assertEqual(Alloc.search_count([]), alloc_before)
        ov = line.override_ids.filtered(lambda o: o.field_name == 'accrual_plan_override_id')
        self.assertTrue(ov)
        self.assertIn('Invest', ov.new_value)

    def test_reason_required(self):
        emp = self._make_employee('No Reason Emp')
        line = self._make_line(emp)
        exc = self._make_exception(line, 'identity_confirmation')
        wiz = self.env['htor.exception.review.wizard'].create({
            'exception_id': exc.id,
            'run_id': self.htor_run.id,
            'employee_line_id': line.id,
            'code': 'identity_confirmation',
            'identity_decision': 'confirm',
            'reason': '   ',
        })
        with self.assertRaises(UserError):
            wiz.action_apply_decision()

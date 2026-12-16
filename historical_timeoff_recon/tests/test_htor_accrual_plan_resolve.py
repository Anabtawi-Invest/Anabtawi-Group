# -*- coding: utf-8 -*-
"""Accrual plan resolver must never cross companies."""
from odoo.tests.common import TransactionCase


class TestHtorAccrualPlanResolve(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Plan = cls.env['hr.leave.accrual.plan']
        if 'company_id' not in Plan._fields:
            return
        Company = cls.env['res.company']
        cls.co_a = Company.create({'name': 'HTOR Test Co A'})
        cls.co_b = Company.create({'name': 'HTOR Test Co B'})
        cls.plan_a = Plan.create({
            'name': 'Annual Leave Monthly Accrual HTOR A',
            'company_id': cls.co_a.id,
        })
        cls.plan_b = Plan.create({
            'name': 'Annual Leave Monthly Accrual HTOR B',
            'company_id': cls.co_b.id,
        })
        cls.emp_a = cls.env['hr.employee'].create({
            'name': 'HTOR Emp A',
            'company_id': cls.co_a.id,
        })
        cls.emp_b = cls.env['hr.employee'].create({
            'name': 'HTOR Emp B',
            'company_id': cls.co_b.id,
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
        cls.line_b = cls.env['htor.employee'].create({
            'run_id': cls.htor_run.id,
            'employee_id': cls.emp_b.id,
        })

    def test_resolves_employee_company_plan(self):
        Plan = self.env['hr.leave.accrual.plan']
        if 'company_id' not in Plan._fields:
            self.skipTest('plan.company_id missing')
        types = self.env['pfr.settlement'].leave_types(self.co_a)
        plan, alloc = self.line_a._htor_resolve_accrual_plan(self.emp_a, types)
        self.assertEqual(plan, self.plan_a)
        self.assertFalse(alloc)
        msgs = self.htor_run.exception_ids.filtered(
            lambda e: e.employee_line_id == self.line_a)
        self.assertTrue(msgs.filtered(lambda e: e.code == 'missing_accrual_allocation'))
        self.assertFalse(msgs.filtered(lambda e: e.blocking))

    def test_never_picks_other_company_plan(self):
        Plan = self.env['hr.leave.accrual.plan']
        if 'company_id' not in Plan._fields:
            self.skipTest('plan.company_id missing')
        types = self.env['pfr.settlement'].leave_types(self.co_b)
        plan, _alloc = self.line_b._htor_resolve_accrual_plan(self.emp_b, types)
        self.assertEqual(plan, self.plan_b)
        self.assertNotEqual(plan, self.plan_a)

    def test_missing_company_plan_is_blocking(self):
        Plan = self.env['hr.leave.accrual.plan']
        if 'company_id' not in Plan._fields:
            self.skipTest('plan.company_id missing')
        orphan_co = self.env['res.company'].create({'name': 'HTOR Orphan Co'})
        emp = self.env['hr.employee'].create({
            'name': 'HTOR Orphan Emp',
            'company_id': orphan_co.id,
        })
        line = self.env['htor.employee'].create({
            'run_id': self.htor_run.id,
            'employee_id': emp.id,
        })
        types = self.env['pfr.settlement'].leave_types(orphan_co)
        plan, _alloc = line._htor_resolve_accrual_plan(emp, types)
        self.assertFalse(plan)
        blocking = self.htor_run.exception_ids.filtered(
            lambda e: e.employee_line_id == line and e.code == 'missing_accrual_plan' and e.blocking)
        self.assertTrue(blocking)

# -*- coding: utf-8 -*-
"""Excel import + Arabic matching tests (no allocation / payslip writes)."""
import base64
import io
from odoo.tests.common import TransactionCase

from odoo.addons.historical_timeoff_recon.models.htor_arabic import normalize_arabic_name

try:
    import openpyxl
except ImportError:  # pragma: no cover
    openpyxl = None


class TestHtorArabicNormalize(TransactionCase):

    def test_hamza_variants(self):
        self.assertEqual(normalize_arabic_name('أحمد'), normalize_arabic_name('احمد'))
        self.assertEqual(normalize_arabic_name('إبراهيم'), normalize_arabic_name('ابراهيم'))
        self.assertEqual(normalize_arabic_name('آمنة'), normalize_arabic_name('امنه'))

    def test_spaces_and_tashkeel(self):
        self.assertEqual(
            normalize_arabic_name('  وفاء   عواد  '),
            normalize_arabic_name('وفاء عواد'),
        )
        # tashkeel stripped
        self.assertEqual(
            normalize_arabic_name('مُحَمَّد'),
            normalize_arabic_name('محمد'),
        )


class TestHtorImportMatch(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if not openpyxl:
            return
        Employee = cls.env['hr.employee'].with_context(active_test=False)
        # Unique matched employee
        cls.emp_wafa = Employee.create({
            'name': 'WAFA AWWAD',
            **({'name_arabic': 'وفاء عواد محمد صبيحات'} if 'name_arabic' in Employee._fields else {}),
        })
        # Ambiguous pair — same Arabic
        cls.emp_dup_a = Employee.create({
            'name': 'AHMAD ONE',
            **({'name_arabic': 'احمد محمد'} if 'name_arabic' in Employee._fields else {}),
        })
        cls.emp_dup_b = Employee.create({
            'name': 'AHMAD TWO',
            **({'name_arabic': 'أحمد محمد'} if 'name_arabic' in Employee._fields else {}),
        })
        cls.htor_run = cls.env['htor.run'].create({
            'date_from': '2026-08-01',
            'date_to': '2026-11-30',
            'company_id': cls.env.company.id,
        })

    def _xlsx_b64(self, rows):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(['الاسم', 'Annual Regular', 'Extra Hours', 'Paid Time Off'])
        for r in rows:
            ws.append(r)
        buf = io.BytesIO()
        wb.save(buf)
        return base64.b64encode(buf.getvalue())

    def test_import_matched_unmatched_ambiguous(self):
        if not openpyxl:
            self.skipTest('openpyxl missing')
        if 'name_arabic' not in self.env['hr.employee']._fields:
            self.skipTest('name_arabic field not installed')

        # Excel Extra/PTO are days (×8 → hours), Annual is days
        self.htor_run.excel_file = self._xlsx_b64([
            ['وفاء عواد محمد صبيحات', 3.5, 3.565, 2.07],   # matched
            ['أَحمد محمد', 1.0, 1.0, 0.0],                   # ambiguous
            ['موظف غير موجود', 0.5, 0.125, 0.25],           # unmatched
        ])
        self.htor_run.excel_filename = 'openings.xlsx'
        self.htor_run.action_import_excel()

        lines = self.htor_run.import_line_ids
        matched = lines.filtered(lambda l: l.match_status == 'matched')
        ambiguous = lines.filtered(lambda l: l.match_status == 'ambiguous')
        unmatched = lines.filtered(lambda l: l.match_status == 'unmatched')

        self.assertEqual(len(matched), 1, matched.mapped('raw_arabic_name'))
        self.assertEqual(matched.employee_id, self.emp_wafa)
        self.assertEqual(matched.employee_company_id, self.emp_wafa.company_id)
        # days × 8 only — Excel Extra/PTO already weighted; never ×1.25/×1.5 again
        self.assertAlmostEqual(matched.open_extra_h, 28.52)  # 3.565 × 8
        self.assertAlmostEqual(matched.open_pto_h, 16.56)    # 2.07 × 8
        self.assertAlmostEqual(matched.open_annual_regular_d, 3.5)
        self.assertNotAlmostEqual(matched.open_extra_h, 3.565 * 8 * 1.25)
        self.assertNotAlmostEqual(matched.open_pto_h, 2.07 * 8 * 1.5)

        self.assertEqual(len(ambiguous), 1, ambiguous.mapped('note'))
        self.assertFalse(ambiguous.employee_id)
        self.assertTrue(set(ambiguous.candidate_ids.ids) >= {self.emp_dup_a.id, self.emp_dup_b.id}
                        or len(ambiguous.candidate_ids) >= 2)

        self.assertEqual(len(unmatched), 1)
        self.assertEqual(unmatched.raw_arabic_name, 'موظف غير موجود')
        self.assertFalse(unmatched.employee_id)

        # Audit attachment preserved
        self.assertTrue(self.htor_run.excel_attachment_id)
        self.assertEqual(self.htor_run.state, 'imported')

    def test_import_openings_days_times_8_only(self):
        """Approved Excel: Extra/PTO already weighted; import = days×8, Annual = days."""
        if not openpyxl:
            self.skipTest('openpyxl missing')
        if 'name_arabic' not in self.env['hr.employee']._fields:
            self.skipTest('name_arabic field not installed')
        # Extra 10 weighted days, PTO 15 weighted days, Annual 5 days
        self.htor_run.excel_file = self._xlsx_b64([
            ['وفاء عواد محمد صبيحات', 5.0, 10.0, 15.0],
        ])
        self.htor_run.excel_filename = 'weighted_openings.xlsx'
        self.htor_run.action_import_excel()
        line = self.htor_run.import_line_ids.filtered(lambda l: l.match_status == 'matched')
        self.assertTrue(line)
        self.assertAlmostEqual(line.open_extra_h, 80.0)   # 10 × 8, not 10×8×1.25
        self.assertAlmostEqual(line.open_pto_h, 120.0)    # 15 × 8, not 15×8×1.5
        self.assertAlmostEqual(line.open_annual_regular_d, 5.0)
        self.assertNotAlmostEqual(line.open_extra_h, 100.0)
        self.assertNotAlmostEqual(line.open_pto_h, 180.0)

    def test_excel_duplicate_names_flagged(self):
        if not openpyxl:
            self.skipTest('openpyxl missing')
        self.htor_run.excel_file = self._xlsx_b64([
            ['اسم مكرر', 1, 1, 1],
            ['اسم مكرر', 2, 2, 2],
        ])
        self.htor_run.excel_filename = 'dup.xlsx'
        self.htor_run.action_import_excel()
        dups = self.htor_run.import_line_ids.filtered(lambda l: l.match_status == 'duplicate')
        self.assertEqual(len(dups), 2)

    def test_validate_blocks_ambiguous(self):
        if not openpyxl or 'name_arabic' not in self.env['hr.employee']._fields:
            self.skipTest('prereq missing')
        self.htor_run.excel_file = self._xlsx_b64([
            ['وفاء عواد محمد صبيحات', 1, 1, 1],
            ['أحمد محمد', 1, 1, 1],
        ])
        self.htor_run.excel_filename = 'v.xlsx'
        self.htor_run.action_import_excel()
        with self.assertRaises(Exception):
            self.htor_run.action_mark_validated()

    def test_validate_allows_unmatched_skips_them(self):
        if not openpyxl or 'name_arabic' not in self.env['hr.employee']._fields:
            self.skipTest('prereq missing')
        self.htor_run.excel_file = self._xlsx_b64([
            ['وفاء عواد محمد صبيحات', 3.5, 1.25, 1.0],  # Extra/PTO days
            ['غير موجود بالكامل', 1, 1, 1],
        ])
        self.htor_run.excel_filename = 'ok.xlsx'
        self.htor_run.action_import_excel()
        self.htor_run.action_mark_validated()
        self.assertEqual(self.htor_run.state, 'validated')
        self.assertIn(self.emp_wafa, self.htor_run.employee_ids.mapped('employee_id'))
        self.assertAlmostEqual(
            self.htor_run.employee_ids.filtered(
                lambda e: e.employee_id == self.emp_wafa).open_extra_h, 10.0)
        # unmatched never becomes an employee line
        self.assertFalse(any(
            (e.employee_id.name if e.employee_id else '') == 'غير موجود بالكامل'
            for e in self.htor_run.employee_ids
        ))


class TestHtorImportGuarantees(TransactionCase):
    """E2E guarantees: new hires, run isolation, no allocation/payslip side effects."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        if not openpyxl:
            return
        Employee = cls.env['hr.employee'].with_context(active_test=False)
        vals = {'name': 'WAFA AWWAD GUARANTEE'}
        if 'name_arabic' in Employee._fields:
            vals['name_arabic'] = 'وفاء عواد ضمان'
        cls.emp_wafa = Employee.create(vals)
        cls.htor_run = cls.env['htor.run'].create({
            'date_from': '2026-08-01',
            'date_to': '2026-11-30',
            'company_id': cls.env.company.id,
        })

    def _xlsx_b64(self, rows):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(['الاسم', 'Annual Regular', 'Extra Hours', 'Paid Time Off'])
        for r in rows:
            ws.append(r)
        buf = io.BytesIO()
        wb.save(buf)
        return base64.b64encode(buf.getvalue())

    def test_new_hire_gets_zero_opening(self):
        if not openpyxl or 'name_arabic' not in self.env['hr.employee']._fields:
            self.skipTest('prereq missing')
        Emp = self.env['hr.employee'].with_context(active_test=False)
        hire_vals = {'name': 'NEW HIRE DURING PERIOD'}
        if 'name_arabic' in Emp._fields:
            hire_vals['name_arabic'] = 'موظف جديد فترة'
        new_hire = Emp.create(hire_vals)
        # Odoo 19: contract_date_start is related to hr.version (not a DB column)
        if 'contract_date_start' in new_hire._fields:
            new_hire.write({'contract_date_start': '2026-09-15'})
        elif 'first_contract_date' in new_hire._fields:
            new_hire.write({'first_contract_date': '2026-09-15'})
        else:
            self.skipTest('no hire-date field on hr.employee')
        self.assertTrue(
            new_hire.contract_date_start or getattr(new_hire, 'first_contract_date', False),
            'hire date must be set for zero-opening detection',
        )

        self.htor_run.excel_file = self._xlsx_b64([
            ['وفاء عواد ضمان', 3.5, 1.25, 1.0],
        ])
        self.htor_run.excel_filename = 'newhire.xlsx'
        self.htor_run.action_import_excel()
        self.htor_run.action_mark_validated()

        zero_lines = self.htor_run.employee_ids.filtered(
            lambda e: e.employee_id == new_hire and e.auto_zero_opening)
        self.assertEqual(len(zero_lines), 1)
        self.assertAlmostEqual(zero_lines.open_extra_h, 0.0)
        self.assertAlmostEqual(zero_lines.open_pto_h, 0.0)
        self.assertAlmostEqual(zero_lines.open_annual_regular_d, 0.0)

    def test_manual_match_then_validate(self):
        if not openpyxl or 'name_arabic' not in self.env['hr.employee']._fields:
            self.skipTest('prereq missing')
        Emp = self.env['hr.employee'].with_context(active_test=False)
        orphan = Emp.create({
            'name': 'MANUAL MATCH EMP',
            'name_arabic': 'مطابقة يدوية فريدة',
        })
        self.htor_run.excel_file = self._xlsx_b64([
            ['وفاء عواد ضمان', 1, 0.25, 0.375],  # Extra 2h, PTO 3h after ×8
            ['اسم غير مطابق ابدا', 4, 0.625, 0.75],  # Extra 5h after ×8
        ])
        self.htor_run.excel_filename = 'manual.xlsx'
        self.htor_run.action_import_excel()
        unmatched = self.htor_run.import_line_ids.filtered(lambda l: l.match_status == 'unmatched')
        self.assertTrue(unmatched)
        line = unmatched[0]
        line.employee_id = orphan
        line.action_set_manual_match()
        self.assertEqual(line.match_status, 'manual')
        self.htor_run.action_mark_validated()
        self.assertIn(orphan, self.htor_run.employee_ids.mapped('employee_id'))
        self.assertAlmostEqual(
            self.htor_run.employee_ids.filtered(lambda e: e.employee_id == orphan).open_extra_h, 5.0)

    def test_second_run_does_not_touch_first(self):
        if not openpyxl or 'name_arabic' not in self.env['hr.employee']._fields:
            self.skipTest('prereq missing')
        self.htor_run.excel_file = self._xlsx_b64([['وفاء عواد ضمان', 3.5, 1.25, 1.0]])
        self.htor_run.excel_filename = 'run1.xlsx'
        self.htor_run.action_import_excel()
        self.htor_run.action_mark_validated()
        run1_id = self.htor_run.id
        run1_line_ids = self.htor_run.import_line_ids.ids
        run1_emp_ids = self.htor_run.employee_ids.ids
        run1_attach = self.htor_run.excel_attachment_id.id
        run1_state = self.htor_run.state
        run1_open_extra = self.htor_run.employee_ids[:1].open_extra_h

        run2 = self.env['htor.run'].create({
            'date_from': '2026-08-01',
            'date_to': '2026-11-30',
            'company_id': self.env.company.id,
        })
        run2.excel_file = self._xlsx_b64([['وفاء عواد ضمان', 9.0, 12.375, 11.0]])
        run2.excel_filename = 'run2.xlsx'
        run2.action_import_excel()
        run2.action_mark_validated()

        run1 = self.env['htor.run'].browse(run1_id)
        self.assertEqual(run1.state, run1_state)
        self.assertEqual(run1.import_line_ids.ids, run1_line_ids)
        self.assertEqual(run1.employee_ids.ids, run1_emp_ids)
        self.assertEqual(run1.excel_attachment_id.id, run1_attach)
        self.assertAlmostEqual(run1.employee_ids[:1].open_extra_h, run1_open_extra)
        self.assertNotEqual(run2.id, run1.id)
        self.assertTrue(all(lid not in run2.import_line_ids.ids for lid in run1_line_ids))

    def test_import_and_validate_never_touch_allocations_or_payslips(self):
        if not openpyxl or 'name_arabic' not in self.env['hr.employee']._fields:
            self.skipTest('prereq missing')
        Alloc = self.env['hr.leave.allocation'].sudo()
        Slip = self.env['hr.payslip'].sudo()
        alloc_before = Alloc.search_count([])
        slip_before = Slip.search_count([])
        alloc_ids = set(Alloc.search([]).ids)
        slip_ids = set(Slip.search([]).ids)

        self.htor_run.excel_file = self._xlsx_b64([
            ['وفاء عواد ضمان', 3.5, 1.25, 1.0],
            ['غير موجود', 1, 1, 1],
        ])
        self.htor_run.excel_filename = 'sidefx.xlsx'
        self.htor_run.action_import_excel()
        self.htor_run.action_mark_validated()

        self.assertEqual(Alloc.search_count([]), alloc_before)
        self.assertEqual(Slip.search_count([]), slip_before)
        self.assertEqual(set(Alloc.search([]).ids), alloc_ids)
        self.assertEqual(set(Slip.search([]).ids), slip_ids)
        self.assertFalse(self.htor_run.allocation_ids)


class TestHtorNormalizeStandalone(TransactionCase):
    """Examples for the report — pure normalize cases."""

    def test_examples_table(self):
        examples = [
            ('أحمد', 'احمد', 'matched_normalize'),
            ('وفاء  عواد', 'وفاء عواد', 'matched_spaces'),
            ('موظف غير موجود', 'موظف غير موجود', 'unmatched_identity'),
        ]
        for a, b, _label in examples:
            self.assertEqual(normalize_arabic_name(a), normalize_arabic_name(b))

# -*- coding: utf-8 -*-
"""Excel opening-balance import + Arabic employee matching for HTOR.

Read-only vs Time Off / payslips: only creates htor.import.line records and
an ir.attachment snapshot of the uploaded file.
"""
import base64
import io
import logging

from odoo import api, fields, models, _
from odoo.exceptions import UserError

from .htor_arabic import normalize_arabic_name

_logger = logging.getLogger(__name__)

try:
    import openpyxl
except ImportError:  # pragma: no cover
    openpyxl = None


class HtorRunImport(models.Model):
    _inherit = 'htor.run'

    excel_file = fields.Binary(string='Opening Balances Excel', attachment=False)
    excel_filename = fields.Char()
    import_matched_count = fields.Integer(compute='_compute_import_stats')
    import_unmatched_count = fields.Integer(compute='_compute_import_stats')
    import_ambiguous_count = fields.Integer(compute='_compute_import_stats')
    import_duplicate_count = fields.Integer(compute='_compute_import_stats')
    import_manual_count = fields.Integer(compute='_compute_import_stats')

    @api.depends('import_line_ids', 'import_line_ids.match_status')
    def _compute_import_stats(self):
        for run in self:
            lines = run.import_line_ids
            run.import_matched_count = len(lines.filtered(lambda l: l.match_status == 'matched'))
            run.import_unmatched_count = len(lines.filtered(lambda l: l.match_status == 'unmatched'))
            run.import_ambiguous_count = len(lines.filtered(lambda l: l.match_status == 'ambiguous'))
            run.import_duplicate_count = len(lines.filtered(lambda l: l.match_status == 'duplicate'))
            run.import_manual_count = len(lines.filtered(lambda l: l.match_status == 'manual'))

    def action_import_excel(self):
        """Parse Excel, match Arabic names, replace import lines. No allocations / payslips."""
        self.ensure_one()
        if self.state not in ('draft', 'imported'):
            raise UserError(_('Import is only allowed in Draft or Imported state. Create a new run to re-import.'))
        if not self.excel_file:
            raise UserError(_('Upload an Excel file first.'))
        if not openpyxl:
            raise UserError(_("The Python package 'openpyxl' is required to read .xlsx files."))

        rows = self._htor_parse_excel()
        if not rows:
            raise UserError(_('No employee rows found in the Excel file.'))

        # Preserve original file as attachment (audit)
        attachment = self.env['ir.attachment'].sudo().create({
            'name': self.excel_filename or 'htor_openings.xlsx',
            'type': 'binary',
            'datas': self.excel_file,
            'res_model': self._name,
            'res_id': self.id,
            'mimetype': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            'description': _('HTOR opening balances source Excel'),
        })

        # Build employee index once (all companies user can see; include archived)
        index = self._htor_build_employee_name_index()

        # Detect duplicate names inside Excel itself
        excel_keys = {}
        for row in rows:
            key = row['normalized_name']
            excel_keys.setdefault(key, []).append(row)

        self.import_line_ids.unlink()
        ImportLine = self.env['htor.import.line']
        for row in rows:
            key = row['normalized_name']
            if len(excel_keys.get(key, [])) > 1:
                status, emp, note = 'duplicate', False, _(
                    'Duplicate Arabic name in Excel (%s rows).') % len(excel_keys[key])
            else:
                status, emp, note = self._htor_match_employee(key, row['raw_arabic_name'], index)

            vals = {
                'run_id': self.id,
                'raw_arabic_name': row['raw_arabic_name'],
                'normalized_name': key,
                'employee_id': emp.id if emp else False,
                'employee_company_id': emp.company_id.id if emp else False,
                'match_status': status,
                'open_extra_h': row['open_extra_h'],
                'open_pto_h': row['open_pto_h'],
                'open_annual_regular_d': row['open_annual_regular_d'],
                'note': note,
            }
            if status == 'ambiguous':
                cands = index.get(key) or self.env['hr.employee']
                if cands:
                    vals['candidate_ids'] = [(6, 0, cands.ids)]
            ImportLine.create(vals)

        self.write({
            'excel_attachment_id': attachment.id,
            'state': 'imported',
        })
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'htor.run',
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'current',
        }

    def _htor_parse_excel(self):
        """Parse openings from the approved Excel (Book_all_PTO_x1.5.xlsx rules).

        Excel columns are already final weighted openings for Extra/PTO:
        - Extra Hours Start: days already ×1.25-weighted → store hours = days × 8 only
        - PTO Start: days already ×1.5-weighted → store hours = days × 8 only
        - Start Balance (Annual Regular): days as-is (no OT/PH multiplier)

        Never apply OT_RATE / PH_RATE on import.
        """
        from .htor_constants import DAILY_HOURS

        self.ensure_one()
        data = base64.b64decode(self.excel_file)
        wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=True)
        ws = wb.active
        rows_iter = ws.iter_rows(values_only=True)

        header = None
        for candidate in rows_iter:
            if candidate and any(c is not None and str(c).strip() != '' for c in candidate):
                header = candidate
                break
        if not header:
            return []

        name_idx = annual_idx = extra_idx = pto_idx = None
        for i, cell in enumerate(header or []):
            label = normalize_arabic_name(cell)
            if not label:
                continue
            if name_idx is None and (
                'name' in label or 'employee' in label or 'موظف' in label
                or 'اسم' in label or 'العربي' in label
            ):
                name_idx = i
                continue
            if extra_idx is None and (
                'extra' in label or 'overtime' in label or 'اضاف' in label or 'إضاف' in label
            ):
                extra_idx = i
                continue
            if pto_idx is None and (
                'pto' in label or 'paid time' in label or 'مدفوع' in label
                or 'time off' in label or 'بدل عطل' in label
            ):
                pto_idx = i
                continue
            if annual_idx is None and (
                'annual' in label or 'سنو' in label or 'regular' in label
                or 'opening' in label or 'رصيد' in label or 'افتتاح' in label
                or 'start balance' in label or 'start' in label or 'balance' in label
            ):
                annual_idx = i
        if name_idx is None:
            name_idx = 0
        if annual_idx is None:
            annual_idx = 1

        def _num(val, label, emp_name):
            try:
                return float(val or 0.0)
            except (TypeError, ValueError) as exc:
                raise UserError(_("Invalid %s for %s: %s") % (label, emp_name, val)) from exc

        rows = []
        for row in rows_iter:
            if not row or name_idx >= len(row):
                continue
            name = row[name_idx]
            if name is None or str(name).strip() == '':
                continue
            emp_name = str(name).strip()
            key = normalize_arabic_name(emp_name)
            if key in ('total', 'grand total', 'property total', 'المجموع'):
                continue
            # Excel Extra/PTO are days (LBR convention) → store hours on HTOR lines
            extra_days = _num(
                row[extra_idx] if extra_idx is not None and extra_idx < len(row) else 0,
                _('Extra Hours'), emp_name)
            pto_days = _num(
                row[pto_idx] if pto_idx is not None and pto_idx < len(row) else 0,
                _('PTO'), emp_name)
            rows.append({
                'raw_arabic_name': emp_name,
                'normalized_name': key,
                'open_annual_regular_d': _num(
                    row[annual_idx] if annual_idx < len(row) else 0, _('Annual Regular'), emp_name),
                'open_extra_h': round(extra_days * DAILY_HOURS, 6),
                'open_pto_h': round(pto_days * DAILY_HOURS, 6),
            })
        return rows

    def _htor_build_employee_name_index(self):
        """{normalized_name: hr.employee recordset} across accessible companies."""
        Employee = self.env['hr.employee'].with_context(active_test=False).sudo()
        domain = [('company_id', 'in', self.env.companies.ids)]
        employees = Employee.search(domain)
        index = {}
        for emp in employees:
            keys = set()
            if emp.name:
                keys.add(normalize_arabic_name(emp.name))
            if 'name_arabic' in emp._fields and emp.name_arabic:
                keys.add(normalize_arabic_name(emp.name_arabic))
            for key in keys:
                if not key:
                    continue
                index.setdefault(key, Employee.browse())
                index[key] |= emp
        return index

    def _htor_match_employee(self, key, raw_name, index):
        """Return (status, employee|False, note). Never auto-picks ambiguous sets."""
        hits = index.get(key, self.env['hr.employee'])
        if len(hits) == 1:
            return 'matched', hits[0], ''
        if len(hits) > 1:
            return 'ambiguous', False, _(
                'Ambiguous: %s Odoo employees share this normalized name.') % len(hits)

        # Soft ilike fallback — still require exactly one exact-normalized hit
        Employee = self.env['hr.employee'].with_context(active_test=False).sudo()
        domain = [
            ('company_id', 'in', self.env.companies.ids),
            '|', ('name', 'ilike', raw_name),
        ]
        if 'name_arabic' in Employee._fields:
            domain = [
                ('company_id', 'in', self.env.companies.ids),
                '|', ('name_arabic', 'ilike', raw_name), ('name', 'ilike', raw_name),
            ]
        found = Employee.search(domain, limit=20)
        exact = found.filtered(
            lambda e: normalize_arabic_name(e.name) == key
            or ('name_arabic' in e._fields and normalize_arabic_name(e.name_arabic) == key)
        )
        if len(exact) == 1:
            return 'matched', exact[0], _('Matched via soft search + exact normalize.')
        if len(exact) > 1:
            return 'ambiguous', False, _(
                'Ambiguous soft search: %s exact normalized hits.') % len(exact)
        if len(found) == 1:
            # Single ilike hit but normalize differs — still treat as ambiguous for safety
            return 'ambiguous', False, _(
                'Single fuzzy hit but normalized names differ — review manually.')
        if len(found) > 1:
            return 'ambiguous', False, _('Multiple fuzzy hits — review manually.')
        return 'unmatched', False, _('Employee not found in Odoo.')

    def action_mark_validated(self):
        for run in self:
            if run.state != 'imported':
                raise UserError(_('Validate only after a successful import.'))
            blocking = run.import_line_ids.filtered(
                lambda l: l.match_status in ('unmatched', 'ambiguous', 'duplicate'))
            # Unmatched stay listed but must not block the whole run — they are excluded
            # from employee sync. Ambiguous/duplicate must be resolved or cleared first.
            hard = blocking.filtered(lambda l: l.match_status in ('ambiguous', 'duplicate'))
            if hard:
                raise UserError(_(
                    'Resolve or remove %s ambiguous/duplicate import line(s) before validation. '
                    'Unmatched rows are kept for review and skipped from calculation.',
                ) % len(hard))
            run._htor_sync_employees_from_import()
            run._htor_add_zero_opening_new_hires()
            run.write({'state': 'validated'})
        return True

    def _htor_sync_employees_from_import(self):
        """Create/update htor.employee from matched/manual import lines only."""
        self.ensure_one()
        EmpLine = self.env['htor.employee']
        existing = {e.employee_id.id: e for e in self.employee_ids if e.employee_id}
        keep_ids = set()
        for line in self.import_line_ids.filtered(
                lambda l: l.employee_id and l.match_status in ('matched', 'manual')):
            emp = line.employee_id
            if getattr(emp, 'profile_employment_status', None) == 'terminated':
                cat = 'terminated'
            elif emp.active:
                cat = 'active'
            else:
                cat = 'terminated'
            vals = {
                'run_id': self.id,
                'employee_id': emp.id,
                'category': cat,
                'open_extra_h': line.open_extra_h,
                'open_pto_h': line.open_pto_h,
                'open_annual_regular_d': line.open_annual_regular_d,
            }
            if emp.id in existing:
                existing[emp.id].write(vals)
                keep_ids.add(emp.id)
            else:
                created = EmpLine.create(vals)
                keep_ids.add(created.employee_id.id)
                existing[emp.id] = created
        # Remove prior employee lines not in this import (except zero-opening new hires added later)
        obsolete = self.employee_ids.filtered(
            lambda e: e.employee_id.id not in keep_ids and not e.auto_zero_opening)
        obsolete.unlink()

    def _htor_add_zero_opening_new_hires(self):
        """Employees hired during the recon period, not in Excel → zero openings."""
        self.ensure_one()
        EmpLine = self.env['htor.employee']
        Employee = self.env['hr.employee'].with_context(active_test=False).sudo()
        already = self.employee_ids.mapped('employee_id').ids
        domain = [('company_id', 'in', self.env.companies.ids), ('id', 'not in', already or [0])]
        # Hire date fields
        candidates = Employee.search(domain)
        for emp in candidates:
            hire = (
                getattr(emp, 'contract_date_start', False)
                or getattr(emp, 'first_contract_date', False)
                or False
            )
            version = getattr(emp, 'version_id', False)
            if not hire and version:
                hire = getattr(version, 'contract_date_start', False) or getattr(version, 'date_start', False)
            if not hire:
                continue
            if self.date_from <= hire <= self.date_to:
                EmpLine.create({
                    'run_id': self.id,
                    'employee_id': emp.id,
                    'category': 'active' if emp.active else 'terminated',
                    'open_extra_h': 0.0,
                    'open_pto_h': 0.0,
                    'open_annual_regular_d': 0.0,
                    'auto_zero_opening': True,
                    'hire_date': hire,
                })

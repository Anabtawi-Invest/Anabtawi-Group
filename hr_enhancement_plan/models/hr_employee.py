# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models


class HrEmployee(models.Model):
    _inherit = 'hr.employee'

    def _get_group_matched_employees(self):
        """
        Return this employee plus any other employees (any company, incl. archived)
        that share the same name and employee number.
        """
        self.ensure_one()
        Employee = self.env['hr.employee'].sudo().with_context(active_test=False)
        name = (self.name or '').strip()
        if not name:
            return self.sudo()

        number = ''
        if 'employee_number' in self._fields:
            number = (self.employee_number or '').strip()
        if not number:
            # Without a shared employee number we cannot safely match across companies.
            return self.sudo()

        return Employee.search([
            ('name', '=ilike', name),
            ('employee_number', '=', number),
        ])

    def _get_group_first_contract_date(self):
        """
        Earliest contract start across this employee and matched group employees
        (same name + employee number), including ended contracts in other companies.
        """
        self.ensure_one()
        employees = self._get_group_matched_employees()
        starts = []
        for emp in employees:
            periods = emp._get_all_contract_dates() or []
            starts.extend(p[0] for p in periods if p and p[0])
        return min(starts) if starts else False

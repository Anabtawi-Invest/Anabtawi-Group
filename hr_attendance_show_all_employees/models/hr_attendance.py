# -*- coding: utf-8 -*-
from odoo import models
from odoo.fields import Domain


class HrAttendance(models.Model):
    _inherit = 'hr.attendance'

    def _read_group_employee_id(self, resources, domain):
        """Expand Overview list AND Gantt to all active company employees.

        Standard Odoo only expands empty employees on Gantt (`gantt_start_date`);
        the grouped list intersects with employees who already have punches.
        We always return every active employee in the allowed companies
        (still respecting attendance-manager scope for non-officers).
        """
        user_domain = Domain(self.env.context.get('user_domain') or Domain.TRUE)
        employee_domain = Domain('company_id', 'in', self.env.context.get('allowed_company_ids', []))
        employee_domain &= Domain('active', '=', True)
        if not self.env.user.has_group('hr_attendance.group_hr_attendance_user'):
            employee_domain &= Domain('attendance_manager_id', '=', self.env.user.id)

        if user_domain.is_true():
            # List + Gantt: show employees even when they have no attendance rows.
            return self.env['hr.employee'].search(employee_domain)

        name_domains = [
            Domain('name', condition.operator, condition.value)
            for condition in user_domain.iter_conditions()
            if condition.field_expr == 'employee_id'
        ]
        if not name_domains:
            return resources | self.env['hr.employee'].search(employee_domain)
        return resources | self.env['hr.employee'].search(Domain.OR(name_domains) & employee_domain)

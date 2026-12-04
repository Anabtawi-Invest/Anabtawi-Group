# -*- coding: utf-8 -*-
from odoo import api, fields, models
from odoo.fields import Domain


class HrAttendance(models.Model):
    _inherit = 'hr.attendance'

    # Re-declare so we can expand empty departments (favorite filters often group by dept).
    department_id = fields.Many2one(
        'hr.department',
        related='employee_id.department_id',
        readonly=True,
        group_expand='_read_group_department_id',
    )

    def _pfr_active_employee_domain(self):
        """All active employees in allowed companies (manager-scoped if needed)."""
        employee_domain = Domain('company_id', 'in', self.env.context.get('allowed_company_ids', []))
        employee_domain &= Domain('active', '=', True)
        if not self.env.user.has_group('hr_attendance.group_hr_attendance_user'):
            employee_domain &= Domain('attendance_manager_id', '=', self.env.user.id)
        return employee_domain

    def _pfr_name_search_domain(self):
        """Keep only typed employee-name searches from the search bar."""
        user_domain = Domain(self.env.context.get('user_domain') or Domain.TRUE)
        if user_domain.is_true():
            return Domain.TRUE
        name_domains = []
        for condition in user_domain.iter_conditions():
            expr = condition.field_expr
            if expr == 'employee_id' and isinstance(condition.value, str):
                name_domains.append(Domain('name', condition.operator, condition.value))
            elif expr in ('employee_id.name', 'name') and isinstance(condition.value, str):
                name_domains.append(Domain('name', condition.operator, condition.value))
        if not name_domains:
            return Domain.TRUE
        return Domain.OR(name_domains)

    def _read_group_employee_id(self, resources, domain):
        """Always expand to active employees — including when a favorite filter is on.

        Standard Odoo keeps only `resources` (people who already have punches) once
        any favorite sets user_domain. That hides zero-punch / filtered-out people.
        """
        employee_domain = self._pfr_active_employee_domain()
        employee_domain &= self._pfr_name_search_domain()
        return self.env['hr.employee'].search(employee_domain)

    def _read_group_department_id(self, departments, domain):
        """Expand department groups to every dept that has active employees.

        The EPM/DEPT favorite often groups the Gantt by department. Without this,
        only departments that already have matching punches appear — and employees
        under missing depts never show.
        """
        employees = self.env['hr.employee'].search(self._pfr_active_employee_domain())
        return employees.mapped('department_id')

    def _pfr_groupby_uses_employee(self, groupby):
        groupby = tuple(groupby or ())
        return any(str(g).split(':')[0] == 'employee_id' for g in groupby)

    def _pfr_groupby_uses_department(self, groupby):
        groupby = tuple(groupby or ())
        return any(str(g).split(':')[0] == 'department_id' for g in groupby)

    def _pfr_force_expand_context(self):
        return self.with_context(read_group_expand=True, gantt_start_date=True)

    @api.model
    def _web_read_group_field_expand(self, groupby):
        """Expand employee OR department even if client omitted read_group_expand.

        Also allow expand when employee_id is not the only groupby (dept + employee).
        """
        field = super()._web_read_group_field_expand(groupby)
        if field:
            return field
        groupby = tuple(groupby or ())
        if not groupby:
            return None
        # Prefer expanding the first groupby level when it is employee/department
        first = str(groupby[0]).split(':')[0]
        if first in ('employee_id', 'department_id'):
            f = self._fields.get(first)
            if f and f.group_expand:
                return f
        return None

    @api.model
    def formatted_read_group(self, domain, groupby=(), aggregates=(), having=(),
                             offset=0, limit=None, order=None):
        """Drop client limit so expand is not discarded for large companies."""
        groupby = tuple(groupby or ())
        if self._pfr_groupby_uses_employee(groupby) or self._pfr_groupby_uses_department(groupby):
            self = self._pfr_force_expand_context()
            limit = None
            offset = 0
        return super().formatted_read_group(
            domain, groupby=groupby, aggregates=aggregates, having=having,
            offset=offset, limit=limit, order=order,
        )

    @api.model
    def web_read_group(self, domain, groupby, aggregates=(), limit=None, offset=0, order=None, **kwargs):
        if self._pfr_groupby_uses_employee(groupby) or self._pfr_groupby_uses_department(groupby):
            self = self._pfr_force_expand_context()
            limit = None
            offset = 0
        return super().web_read_group(
            domain, groupby, aggregates=aggregates, limit=limit, offset=offset, order=order, **kwargs
        )

    @api.model
    def get_gantt_data(self, domain, groupby, read_specification, limit=None, offset=0, **kwargs):
        """Enterprise Gantt: force expand for employee/department rows."""
        if self._pfr_groupby_uses_employee(groupby) or self._pfr_groupby_uses_department(groupby):
            self = self._pfr_force_expand_context()
            limit = None
            offset = 0
        return super().get_gantt_data(
            domain, groupby, read_specification, limit=limit, offset=offset, **kwargs
        )

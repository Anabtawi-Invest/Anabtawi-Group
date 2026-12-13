# -*- coding: utf-8 -*-
from odoo import api, models
from odoo.fields import Domain

# Attendance fields that only bound the period; ignored when choosing employee rows.
PERIOD_FIELDS = ('check_in', 'check_out', 'date')
PERIOD_OPERATORS = ('<', '<=', '>', '>=')
# Attendance field -> hr.employee field, for filters that select employees.
EMPLOYEE_FIELD_MAP = {
    'department_id': 'department_id',
    'manager_id': 'parent_id',
    'attendance_manager_id': 'attendance_manager_id',
    'company_id': 'company_id',
}


class HrAttendance(models.Model):
    _inherit = 'hr.attendance'

    def _pfr_active_employee_domain(self):
        """All active employees in allowed companies (manager-scoped if needed)."""
        employee_domain = Domain('company_id', 'in', self.env.context.get('allowed_company_ids', []))
        employee_domain &= Domain('active', '=', True)
        if not self.env.user.has_group('hr_attendance.group_hr_attendance_user'):
            employee_domain &= Domain('attendance_manager_id', '=', self.env.user.id)
        return employee_domain

    def _pfr_row_domain(self, domain):
        """Use the search-bar domain for employee rows.

        Attendance Gantt adds its own date window, including check_out = False
        for open punches. That window must not hide employees with no check-in.
        """
        if self.env.context.get('gantt_start_date') and 'user_domain' in self.env.context:
            return self.env.context.get('user_domain') or []
        return domain

    def _pfr_employee_filter(self, domain):
        """Translate the attendance search domain into an hr.employee domain.

        Returns None when the domain filters on attendance content (e.g. open
        check-outs, overtime status): rows must then stay limited to employees
        that actually have matching attendances.
        """
        try:
            domain = Domain(self._pfr_row_domain(domain) or [])
        except (TypeError, ValueError):
            return Domain.TRUE
        result = Domain.TRUE
        for condition in domain.iter_conditions():
            expr, operator, value = condition.field_expr, condition.operator, condition.value
            if expr in PERIOD_FIELDS and operator in PERIOD_OPERATORS:
                continue
            if expr.startswith('employee_id.'):
                result &= Domain(expr[len('employee_id.'):], operator, value)
            elif expr == 'employee_id':
                field = 'name' if isinstance(value, str) else 'id'
                result &= Domain(field, operator, value)
            elif expr in EMPLOYEE_FIELD_MAP:
                result &= Domain(EMPLOYEE_FIELD_MAP[expr], operator, value)
            else:
                return None
        return result

    def _pfr_row_employees(self, resources, domain):
        employee_filter = self._pfr_employee_filter(domain)
        if employee_filter is None:
            return resources
        return self.env['hr.employee'].search(self._pfr_active_employee_domain() & employee_filter)

    def _read_group_employee_id(self, resources, domain):
        """Rows = active employees matching the filter, including zero check-ins."""
        return self._pfr_row_employees(resources, domain)

    def _pfr_groupby_names(self, groupby):
        return tuple(str(g).split(':')[0] for g in (groupby or ()))

    def _pfr_m2o_group_value(self, record):
        if not record:
            return False
        return (record.id, record.display_name)

    def _pfr_add_missing_dept_employee_groups(self, groups, domain, aggregates):
        """Add zero-punch employees under department+employee grouping.

        Native expand only supports a single groupby, so favorites grouping by
        department then employee would drop employees without punches.
        """
        aggregates = tuple(aggregates or ())
        present_emp_ids = set()
        for g in groups:
            emp = g.get('employee_id')
            if isinstance(emp, (list, tuple)) and emp:
                present_emp_ids.add(emp[0])
            elif getattr(emp, 'id', None):
                present_emp_ids.add(emp.id)

        employees = self._pfr_row_employees(self.env['hr.employee'], domain)
        empty_aggs = {agg: self._read_group_empty_value(agg) for agg in aggregates}

        extra = []
        for emp in employees:
            if emp.id in present_emp_ids:
                continue
            dept = emp.department_id
            row = {
                'department_id': self._pfr_m2o_group_value(dept),
                'employee_id': self._pfr_m2o_group_value(emp),
                '__extra_domain': [
                    ('department_id', '=', dept.id or False),
                    ('employee_id', '=', emp.id),
                ],
            }
            row.update(empty_aggs)
            extra.append(row)
        return list(groups) + extra

    @api.model
    def formatted_read_group(self, domain, groupby=(), aggregates=(), having=(),
                             offset=0, limit=None, order=None):
        names = self._pfr_groupby_names(groupby)
        if names == ('department_id', 'employee_id'):
            # Native expand with two groupby levels corrupts aggregate tuples.
            self = self.with_context(read_group_expand=False)
            groups = super().formatted_read_group(
                domain, groupby=groupby, aggregates=aggregates, having=having,
                offset=0, limit=None, order=order,
            )
            return self._pfr_add_missing_dept_employee_groups(groups, domain, aggregates)

        if names == ('employee_id',):
            self = self.with_context(read_group_expand=True, gantt_start_date=True)
        return super().formatted_read_group(
            domain, groupby=groupby, aggregates=aggregates, having=having,
            offset=offset, limit=limit, order=order,
        )

    @api.model
    def get_gantt_data(self, domain, groupby, read_specification, limit=None, offset=0,
                       unavailability_fields=None, progress_bar_fields=None,
                       start_date=None, stop_date=None, scale=None):
        names = self._pfr_groupby_names(groupby)
        if names == ('employee_id',):
            self = self.with_context(read_group_expand=True, gantt_start_date=True)
        elif names == ('department_id', 'employee_id'):
            self = self.with_context(read_group_expand=False)
            limit = None
            offset = 0
        return super().get_gantt_data(
            domain, groupby, read_specification,
            limit=limit, offset=offset,
            unavailability_fields=unavailability_fields,
            progress_bar_fields=progress_bar_fields,
            start_date=start_date, stop_date=stop_date, scale=scale,
        )

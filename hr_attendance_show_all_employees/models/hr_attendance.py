# -*- coding: utf-8 -*-
from odoo import api, models
from odoo.fields import Domain


class HrAttendance(models.Model):
    _inherit = 'hr.attendance'

    def _pfr_active_employee_domain(self):
        """All active employees in allowed companies (manager-scoped if needed)."""
        employee_domain = Domain('company_id', 'in', self.env.context.get('allowed_company_ids', []))
        employee_domain &= Domain('active', '=', True)
        if not self.env.user.has_group('hr_attendance.group_hr_attendance_user'):
            employee_domain &= Domain('attendance_manager_id', '=', self.env.user.id)
        return employee_domain

    def _pfr_name_search_domain(self):
        """Keep only typed employee-name searches from the search bar."""
        raw = self.env.context.get('user_domain')
        if not raw:
            return Domain.TRUE
        try:
            user_domain = Domain(raw)
        except Exception:
            return Domain.TRUE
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
        """Expand active employees even when a favorite filter is active."""
        employee_domain = self._pfr_active_employee_domain()
        employee_domain &= self._pfr_name_search_domain()
        return self.env['hr.employee'].search(employee_domain)

    def _pfr_groupby_names(self, groupby):
        return tuple(str(g).split(':')[0] for g in (groupby or ()))

    def _pfr_m2o_group_value(self, record):
        if not record:
            return False
        return (record.id, record.display_name)

    def _pfr_add_missing_dept_employee_groups(self, groups, groupby, aggregates):
        """Add zero-punch employees under department+employee Gantt/list grouping.

        Favorite "Attendances (EPM's & DEPT's)" sets:
            context: {'group_by': ['department_id', 'employee_id']}
        Native expand only supports a single groupby, so empty employees are dropped.
        """
        aggregates = tuple(aggregates or ())
        present_emp_ids = set()
        for g in groups:
            emp = g.get('employee_id')
            if isinstance(emp, (list, tuple)) and emp:
                present_emp_ids.add(emp[0])
            elif getattr(emp, 'id', None):
                present_emp_ids.add(emp.id)

        employees = self.env['hr.employee'].search(self._pfr_active_employee_domain())
        empty_aggs = {
            agg: self._read_group_empty_value(agg.replace(':recordset', ':array_agg') if ':recordset' in agg else agg)
            for agg in aggregates
        }
        # __count is sometimes requested as aggregate alias
        if '__count' in aggregates and '__count' not in empty_aggs:
            empty_aggs['__count'] = 0

        extra = []
        for emp in employees:
            if emp.id in present_emp_ids:
                continue
            dept = emp.department_id
            row = {
                'department_id': self._pfr_m2o_group_value(dept),
                'employee_id': self._pfr_m2o_group_value(emp),
                '__extra_domain': [
                    ('department_id', '=', dept.id) if dept else ('department_id', '=', False),
                    ('employee_id', '=', emp.id),
                ],
            }
            row.update(empty_aggs)
            if '__count' in aggregates:
                row['__count'] = 0
            extra.append(row)
        return list(groups) + extra

    @api.model
    def formatted_read_group(self, domain, groupby=(), aggregates=(), having=(),
                             offset=0, limit=None, order=None):
        names = self._pfr_groupby_names(groupby)
        # Favorite EPM/DEPT groups by department then employee — fill missing employees.
        if names == ('department_id', 'employee_id'):
            # Avoid native expand (len!=1); it corrupts aggregate tuples.
            self = self.with_context(read_group_expand=False)
            groups = super().formatted_read_group(
                domain, groupby=groupby, aggregates=aggregates, having=having,
                offset=0, limit=None, order=order,
            )
            return self._pfr_add_missing_dept_employee_groups(groups, groupby, aggregates)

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
        """Ensure EPM/DEPT multi-groupby still returns zero-punch employees."""
        names = self._pfr_groupby_names(groupby)
        if names == ('employee_id',):
            self = self.with_context(read_group_expand=True, gantt_start_date=True)
        elif names == ('department_id', 'employee_id'):
            # Let formatted_read_group fill missing employees; don't use native expand.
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

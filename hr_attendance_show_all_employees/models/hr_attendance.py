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

    def _read_group_employee_id(self, resources, domain):
        """Expand Overview list AND Gantt to all active company employees.

        Standard Odoo only expands empty employees on Gantt (`gantt_start_date`);
        the grouped list intersects with employees who already have punches.
        We always return every active employee in the allowed companies.
        """
        user_domain = Domain(self.env.context.get('user_domain') or Domain.TRUE)
        employee_domain = self._pfr_active_employee_domain()

        if user_domain.is_true():
            return self.env['hr.employee'].search(employee_domain)

        name_domains = [
            Domain('name', condition.operator, condition.value)
            for condition in user_domain.iter_conditions()
            if condition.field_expr == 'employee_id'
        ]
        if not name_domains:
            return resources | self.env['hr.employee'].search(employee_domain)
        return resources | self.env['hr.employee'].search(Domain.OR(name_domains) & employee_domain)

    def _pfr_groupby_is_employee_only(self, groupby):
        groupby = tuple(groupby or ())
        return bool(groupby) and len(groupby) == 1 and groupby[0].split(':')[0] == 'employee_id'

    @api.model
    def _web_read_group_field_expand(self, groupby):
        """Allow employee expand even when the client forgot read_group_expand."""
        field = super()._web_read_group_field_expand(groupby)
        if field:
            return field
        if self._pfr_groupby_is_employee_only(groupby):
            emp_field = self._fields.get('employee_id')
            if emp_field and emp_field.group_expand:
                return emp_field
        return None

    @api.model
    def formatted_read_group(self, domain, groupby=(), aggregates=(), having=(),
                             offset=0, limit=None, order=None):
        """Drop the client limit when expanding employees so empty rows are kept.

        Odoo skips group_expand entirely when the expanded set would exceed
        `limit` — that hides everyone without punches on large companies.
        """
        groupby = tuple(groupby or ())
        if self._pfr_groupby_is_employee_only(groupby):
            self = self.with_context(read_group_expand=True, gantt_start_date=True)
            limit = None
            offset = 0
        return super().formatted_read_group(
            domain, groupby=groupby, aggregates=aggregates, having=having,
            offset=offset, limit=limit, order=order,
        )

    @api.model
    def web_read_group(self, domain, groupby, aggregates=(), limit=None, offset=0, order=None, **kwargs):
        if self._pfr_groupby_is_employee_only(groupby):
            self = self.with_context(read_group_expand=True, gantt_start_date=True)
            limit = None
            offset = 0
        return super().web_read_group(
            domain, groupby, aggregates=aggregates, limit=limit, offset=offset, order=order, **kwargs
        )

    @api.model
    def get_gantt_data(self, domain, groupby, read_specification, limit=None, offset=0, **kwargs):
        """Enterprise Gantt: force empty employee rows (no punch) to appear."""
        if groupby and str(groupby[0]).split(':')[0] == 'employee_id':
            self = self.with_context(read_group_expand=True, gantt_start_date=True)
            limit = None
            offset = 0
        return super().get_gantt_data(
            domain, groupby, read_specification, limit=limit, offset=offset, **kwargs
        )

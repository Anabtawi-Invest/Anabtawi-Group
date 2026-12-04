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
        any favorite sets user_domain. That hides people under EPM/DEPT favorites.
        """
        employee_domain = self._pfr_active_employee_domain()
        employee_domain &= self._pfr_name_search_domain()
        return self.env['hr.employee'].search(employee_domain)

    def _pfr_groupby_is_employee_only(self, groupby):
        """Odoo expand only supports a single groupby level (aggregate zip)."""
        groupby = tuple(groupby or ())
        return len(groupby) == 1 and str(groupby[0]).split(':')[0] == 'employee_id'

    @api.model
    def get_gantt_data(self, domain, groupby, read_specification, limit=None, offset=0,
                       unavailability_fields=None, progress_bar_fields=None,
                       start_date=None, stop_date=None, scale=None):
        """Force employee expand on Gantt; keep enterprise kwargs intact.

        Do NOT clear `limit` here — that path broke aggregate zip when expand
        interacted with hr_attendance_gantt open-ended rows. Expand itself is
        enough via `_read_group_employee_id` + read_group_expand from web_gantt.
        """
        if self._pfr_groupby_is_employee_only(groupby):
            self = self.with_context(read_group_expand=True, gantt_start_date=True)
        return super().get_gantt_data(
            domain, groupby, read_specification,
            limit=limit, offset=offset,
            unavailability_fields=unavailability_fields,
            progress_bar_fields=progress_bar_fields,
            start_date=start_date, stop_date=stop_date, scale=scale,
        )

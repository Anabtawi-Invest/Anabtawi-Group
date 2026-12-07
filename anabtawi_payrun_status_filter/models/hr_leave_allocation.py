# -*- coding: utf-8 -*-
from odoo import api, models, _
from odoo.exceptions import ValidationError
from odoo.fields import Domain


class HrLeaveAllocation(models.Model):
    _inherit = 'hr.leave.allocation'

    def _domain_employee_id(self):
        """Exclude terminated employees from selection when allocating Time Off balances."""
        domain = super()._domain_employee_id()
        return Domain.AND([domain, [('profile_employment_status', '!=', 'terminated')]])

    def _pfr_allow_terminated_allocation(self, vals=None):
        """Payroll reconciliation may post +/- allocations for terminated employees."""
        if self.env.context.get('pfr_allow_terminated_leave'):
            return True
        name = (vals or {}).get('name') or ''
        return (
            'Extra Hours Reconciliation' in name
            or 'Paid Time Off Reconciliation' in name
        )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            emp_id = vals.get('employee_id')
            if emp_id and not self._pfr_allow_terminated_allocation(vals):
                emp = self.env['hr.employee'].browse(emp_id)
                if emp.profile_employment_status == 'terminated':
                    raise ValidationError(
                        _("Cannot allocate time off balance to terminated employee '%s'.") % emp.name
                    )
        return super().create(vals_list)

    def _get_days_accrued_after(self, end_date):
        """Days credited by a daily accrual for periods after end_date.

        Only daily levels can be rolled back exactly; other frequencies return 0
        and are just stopped at end_date.
        """
        self.ensure_one()
        if self.allocation_type != 'accrual' or not self.lastcall or self.lastcall <= end_date:
            return 0.0
        level = self._get_current_accrual_plan_level_id(self.lastcall)[0]
        if not level or level.frequency != 'daily':
            return 0.0
        periods = (self.lastcall - end_date).days
        if self.accrual_plan_id.accrued_gain_time == 'end':
            periods -= 1
        if periods <= 0:
            return 0.0
        rate = level.added_value
        if level.added_value_type == 'hour':
            rate /= self.employee_id._get_hours_per_day(self.date_from) or 8.0
        return periods * rate

    def write(self, vals):
        if 'employee_id' in vals and vals['employee_id'] and not self._pfr_allow_terminated_allocation(vals):
            emp = self.env['hr.employee'].browse(vals['employee_id'])
            if emp.profile_employment_status == 'terminated':
                raise ValidationError(
                    _("Cannot allocate time off balance to terminated employee '%s'.") % emp.name
                )
        return super().write(vals)

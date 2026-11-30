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

    def write(self, vals):
        if 'employee_id' in vals and vals['employee_id'] and not self._pfr_allow_terminated_allocation(vals):
            emp = self.env['hr.employee'].browse(vals['employee_id'])
            if emp.profile_employment_status == 'terminated':
                raise ValidationError(
                    _("Cannot allocate time off balance to terminated employee '%s'.") % emp.name
                )
        return super().write(vals)

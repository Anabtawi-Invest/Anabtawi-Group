# -*- coding: utf-8 -*-
from odoo import _, models
from odoo.exceptions import ValidationError
from odoo.tools.float_utils import float_compare


class HrLeave(models.Model):
    _inherit = 'hr.leave'

    def _check_validity(self):
        """After core checks, enforce net remaining (positive + negative allocations).

        Consuming only from positive buckets would otherwise allow requests that fit
        the positive bucket but go below the intended net balance after recon
        deductions.
        """
        super()._check_validity()

        for leave in self:
            leave_type = leave.holiday_status_id
            if not leave_type or not leave_type.requires_allocation:
                continue
            if leave.state in ('cancel', 'refuse'):
                continue
            if not leave.employee_id or not leave.date_from:
                continue

            rows = leave_type.get_allocation_data(
                leave.employee_id,
                leave.date_from.date(),
            ).get(leave.employee_id) or []
            if not rows:
                continue

            info = rows[0][1]
            remaining = info.get('virtual_remaining_leaves', 0.0) or 0.0
            allowed_excess = (
                leave_type.max_allowed_negative
                if leave_type.allows_negative
                else 0.0
            )
            if float_compare(remaining, -allowed_excess, precision_digits=2) < 0:
                raise ValidationError(_(
                    "%(name)s does not have a valid allocation for the leave type "
                    "%(leave_type)s to cover that request.",
                    name=leave.employee_id.name,
                    leave_type=leave_type.name,
                ))

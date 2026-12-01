# -*- coding: utf-8 -*-
from odoo import models


class HrEmployee(models.Model):
    _inherit = 'hr.employee'

    def _get_consumed_leaves(self, leave_types, target_date=False, ignore_future=False):
        """Consume leave from positive allocations only; keep negatives in the net balance.

        Negative validated allocations (payroll recon) must reduce the displayed /
        enforceable remaining balance, but must not be used as consumption buckets.
        Odoo's consume loop does ``min(duration, remaining)``; a negative remaining
        inflates uncovered duration and falsely raises "no valid allocation".
        """
        if not self.env.context.get('hr_leave_building_positive_consume'):
            consumed, extra = self.with_context(
                hr_leave_consume_positive_only=True,
                hr_leave_building_positive_consume=True,
            )._get_consumed_leaves(
                leave_types,
                target_date=target_date,
                ignore_future=ignore_future,
            )
            self._hr_leave_reinject_negative_allocations(
                consumed, leave_types, target_date=target_date, ignore_future=ignore_future,
            )
            return consumed, extra

        return super()._get_consumed_leaves(
            leave_types,
            target_date=target_date,
            ignore_future=ignore_future,
        )

    def _hr_leave_reinject_negative_allocations(
        self, consumed, leave_types, target_date=False, ignore_future=False,
    ):
        """Put negative allocations back into the balance maps after positive-only consume."""
        employees = self or self._get_contextual_employee()
        leave_types = leave_types.exists()
        if not employees or not leave_types:
            return

        neg_allocs = self.env['hr.leave.allocation'].with_context(
            active_test=False,
            hr_leave_consume_positive_only=False,
        ).search([
            ('employee_id', 'in', employees.ids),
            ('holiday_status_id', 'in', leave_types.ids),
            ('state', '=', 'validate'),
            ('number_of_days', '<=', 0.0),
        ])

        for allocation in neg_allocs:
            leave_type = allocation.holiday_status_id
            if leave_type.request_unit == 'hour':
                max_leaves = allocation.number_of_hours_display
            else:
                max_leaves = allocation.number_of_days_display

            future_leaves = 0.0
            if (
                allocation.allocation_type == 'accrual'
                and not ignore_future
                and hasattr(allocation, '_get_future_leaves_on')
            ):
                future_leaves = allocation._get_future_leaves_on(
                    target_date or False,
                ) or 0.0
            max_leaves += future_leaves

            consumed[allocation.employee_id][leave_type][allocation].update({
                'max_leaves': max_leaves,
                'accrual_bonus': future_leaves,
                'virtual_remaining_leaves': max_leaves,
                'remaining_leaves': max_leaves,
                'leaves_taken': 0.0,
                'virtual_leaves_taken': 0.0,
            })

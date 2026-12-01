# -*- coding: utf-8 -*-
from odoo import api, models


class HrLeaveAllocation(models.Model):
    _inherit = 'hr.leave.allocation'

    @api.model
    def search(self, domain, offset=0, limit=None, order=None):
        """Optionally hide non-positive allocations from leave consumption."""
        records = super().search(domain, offset=offset, limit=limit, order=order)
        if self.env.context.get('hr_leave_consume_positive_only'):
            return records.filtered(lambda alloc: (alloc.number_of_days or 0.0) > 0.0)
        return records

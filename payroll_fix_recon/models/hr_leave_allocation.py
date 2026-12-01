# -*- coding: utf-8 -*-
import logging
from odoo import api, models

_logger = logging.getLogger(__name__)


class HrLeaveAllocation(models.Model):
    _inherit = 'hr.leave.allocation'

    # Odoo 19: _sql_constraints is ignored. Override core _duration_check
    # (CHECK(number_of_days >= 0)) with a no-op so negative allocations stay valid.
    _duration_check = models.Constraint(
        'CHECK(1=1)',
        'The duration must be valid.',
    )

    def _auto_init(self):
        # Drop any existing duration_check before schema sync recreates ours (CHECK(1=1)).
        # Use a savepoint: a failed ALTER aborts the PG transaction; without ROLLBACK
        # TO SAVEPOINT, module install/upgrade dies with InFailedSqlTransaction.
        cr = self.env.cr
        try:
            cr.execute("SAVEPOINT pfr_drop_duration_check")
            cr.execute(
                "ALTER TABLE hr_leave_allocation "
                "DROP CONSTRAINT IF EXISTS hr_leave_allocation_duration_check"
            )
            cr.execute("RELEASE SAVEPOINT pfr_drop_duration_check")
            _logger.info(
                "[payroll_fix_recon] Dropped hr_leave_allocation_duration_check "
                "before _auto_init (if present)."
            )
        except Exception as e:
            cr.execute("ROLLBACK TO SAVEPOINT pfr_drop_duration_check")
            _logger.warning("[payroll_fix_recon] Constraint drop deferred: %s", e)
        return super()._auto_init()

    @api.constrains('number_of_days', 'number_of_days_display')
    def _check_duration(self):
        """Override Odoo default duration constraint to allow negative leave allocations."""
        return True

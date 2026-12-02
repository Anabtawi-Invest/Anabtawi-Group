# -*- coding: utf-8 -*-
import logging

from odoo import models

_logger = logging.getLogger(__name__)


class HrSalaryRule(models.Model):
    _inherit = 'hr.salary.rule'

    def _peh_sync_term_extra_debit(self, provision_account):
        """Point TERM_EXTRA debit at the OT provision account so termination does not re-expense."""
        if not provision_account:
            return
        debit_field = False
        for fname in ('account_debit', 'debit_account_id'):
            if fname in self._fields:
                debit_field = fname
                break
        if not debit_field:
            _logger.warning(
                "[payroll_extra_hours_provision] no debit account field on hr.salary.rule; "
                "set TERM_EXTRA debit to the OT provision account manually.")
            return
        rules = self.sudo().search([('code', '=', 'TERM_EXTRA')])
        if not rules:
            _logger.info("[payroll_extra_hours_provision] no TERM_EXTRA salary rules found to sync.")
            return
        rules.write({debit_field: provision_account.id})

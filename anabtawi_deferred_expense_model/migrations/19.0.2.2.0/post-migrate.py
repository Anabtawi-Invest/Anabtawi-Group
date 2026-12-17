# -*- coding: utf-8 -*-
import logging

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    """Realign draft recognition dates and analytic on existing deferrals.

    Posted journal dates stay as they are. Analytic is corrected on draft and
    posted recognition entries when the lock date allows the write.
    """
    env = api.Environment(cr, SUPERUSER_ID, {})
    expenses = env["deferred.expense"].search([])
    for expense in expenses:
        try:
            with env.cr.savepoint():
                expense._realign_open_board_dates()
                expense._sync_recognition_analytic()
        except Exception:
            _logger.exception(
                "Skipped deferred expense date/analytic fix for %s",
                expense.display_name,
            )

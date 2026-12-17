# -*- coding: utf-8 -*-
"""Drop obsolete columns from the previous expense-first customization."""


def migrate(cr, version):
    if not version:
        return

    cr.execute(
        """
        SELECT column_name
          FROM information_schema.columns
         WHERE table_name = 'account_move'
           AND column_name = 'deferred_expense_model_id'
        """
    )
    if cr.fetchone():
        cr.execute("ALTER TABLE account_move DROP COLUMN IF EXISTS deferred_expense_model_id")

    cr.execute(
        """
        SELECT column_name
          FROM information_schema.columns
         WHERE table_name = 'account_move_line'
           AND column_name = 'deferred_expense_model_id'
        """
    )
    if cr.fetchone():
        cr.execute("ALTER TABLE account_move_line DROP COLUMN IF EXISTS deferred_expense_model_id")

# -*- coding: utf-8 -*-
"""Remove obsolete move views that still reference deferred_expense_model_id."""

OBSOLETE_VIEW_XMLIDS = (
    "view_move_form_deferred_expense_model",
    "view_move_form_deferred_expense_model_link",
)


def migrate(cr, version):
    if not version:
        return

    cr.execute(
        """
        DELETE FROM ir_ui_view
         WHERE id IN (
            SELECT res_id
              FROM ir_model_data
             WHERE module = 'anabtawi_deferred_expense_model'
               AND model = 'ir.ui.view'
               AND name = ANY(%s)
         )
        """,
        [list(OBSOLETE_VIEW_XMLIDS)],
    )
    cr.execute(
        """
        DELETE FROM ir_model_data
         WHERE module = 'anabtawi_deferred_expense_model'
           AND model = 'ir.ui.view'
           AND name = ANY(%s)
        """,
        [list(OBSOLETE_VIEW_XMLIDS)],
    )

    # Safety: drop leftover columns from the previous customization if still present.
    for table in ("account_move", "account_move_line"):
        cr.execute(
            """
            SELECT 1
              FROM information_schema.columns
             WHERE table_name = %s
               AND column_name = 'deferred_expense_model_id'
            """,
            [table],
        )
        if cr.fetchone():
            cr.execute(
                f'ALTER TABLE "{table}" DROP COLUMN IF EXISTS deferred_expense_model_id'
            )

# -*- coding: utf-8 -*-


def migrate(cr, version):
    """Clear leftover wizard rows so schema upgrade is clean."""
    cr.execute(
        """
        SELECT 1
          FROM information_schema.tables
         WHERE table_name = 'salary_attachment_pause_wizard'
        """
    )
    if cr.fetchone():
        cr.execute("DELETE FROM salary_attachment_pause_wizard")

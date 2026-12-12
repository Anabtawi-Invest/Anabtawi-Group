def migrate(cr, version):
    """Create daily leave company columns if a prior upgrade skipped them."""
    cr.execute(
        """
        SELECT column_name
          FROM information_schema.columns
         WHERE table_name = 'res_company'
           AND column_name IN (
               'daily_leave_type_id',
               'daily_conversion_annual_leave_type_id'
           )
        """
    )
    existing = {row[0] for row in cr.fetchall()}
    if "daily_leave_type_id" not in existing:
        cr.execute(
            "ALTER TABLE res_company ADD COLUMN daily_leave_type_id INTEGER"
        )
    if "daily_conversion_annual_leave_type_id" not in existing:
        cr.execute(
            "ALTER TABLE res_company ADD COLUMN daily_conversion_annual_leave_type_id INTEGER"
        )

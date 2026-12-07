# -*- coding: utf-8 -*-


def post_init_hook(env):
    """Create a Compliance document type for every employee document type.

    Existing employee document lines are not converted here; run the backfill
    (dry run first) from the Odoo shell.
    """
    hr_types = env["hr.health.document.type"].with_context(active_test=False).search([])
    for hr_type in hr_types:
        hr_type._get_compliance_type()

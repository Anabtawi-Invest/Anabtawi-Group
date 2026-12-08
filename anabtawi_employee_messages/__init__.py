# -*- coding: utf-8 -*-
from . import models


def post_init_hook(env):
    """Add Employees Messages admins to any channels created before this change."""
    Channel = env["discuss.channel"].sudo()
    if hasattr(Channel, "_anabtawi_sync_all_employee_hr_admin_members"):
        Channel._anabtawi_sync_all_employee_hr_admin_members()

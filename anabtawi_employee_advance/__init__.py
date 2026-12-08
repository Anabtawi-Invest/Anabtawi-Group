# -*- coding: utf-8 -*-
from . import models


def post_init_hook(env):
    env["approval.category"]._ensure_employee_advance_categories()

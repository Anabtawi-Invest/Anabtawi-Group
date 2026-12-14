# -*- coding: utf-8 -*-


def post_init_hook(env):
    env['hr.job'].with_context(active_test=False).search([])._ensure_job_description()

# -*- coding: utf-8 -*-


def post_init_hook(env):
    """On install: ensure each company has workspaces and centralization points there."""
    env["res.company"].sudo()._anabtawi_ensure_document_workspaces()

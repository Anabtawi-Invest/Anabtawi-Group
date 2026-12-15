# -*- coding: utf-8 -*-
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    Attachment = env["hr.salary.attachment"].sudo()
    if "state" not in Attachment._fields or "resume_from" not in Attachment._fields:
        return
    to_pause = Attachment.search(
        [
            ("resume_from", "!=", False),
            ("state", "in", ["open", "running", "1_open"]),
        ]
    )
    if to_pause:
        to_pause.write({"state": "paused"})

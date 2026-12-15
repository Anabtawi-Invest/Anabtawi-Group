# -*- coding: utf-8 -*-


def post_init_hook(env):
    """Move existing pause configs onto the new Paused status."""
    Attachment = env["hr.salary.attachment"].sudo()
    if "state" not in Attachment._fields:
        return
    to_pause = Attachment.search(
        [
            ("resume_from", "!=", False),
            ("state", "in", ["open", "running", "1_open"]),
        ]
    )
    if to_pause:
        to_pause.write({"state": "paused"})

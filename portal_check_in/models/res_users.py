# -*- coding: utf-8 -*-
from odoo import models


class ResUsers(models.Model):
    _inherit = "res.users"

    def _is_van_portal_user(self):
        """True for van portal users created by portal_internal_transfer."""
        self.ensure_one()
        user = self.sudo()
        if "van_warehouse_id" in user._fields and user.van_warehouse_id:
            return True
        group = self.env.ref(
            "portal_internal_transfer.group_portal_internal_transfer",
            raise_if_not_found=False,
        )
        return bool(group and group in user.group_ids)

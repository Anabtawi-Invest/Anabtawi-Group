# -*- coding: utf-8 -*-
from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    compliance_gm_user_id = fields.Many2one(
        related="company_id.compliance_gm_user_id", readonly=False
    )
    compliance_manager_user_id = fields.Many2one(
        related="company_id.compliance_manager_user_id", readonly=False
    )

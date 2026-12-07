# -*- coding: utf-8 -*-
from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    compliance_hr_responsible_id = fields.Many2one(
        related="company_id.compliance_hr_responsible_id",
        readonly=False,
    )

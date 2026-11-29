from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    construction_currency_id = fields.Many2one(
        related="company_id.currency_id",
        string="Construction Currency",
    )
    construction_gm_threshold = fields.Monetary(
        related="company_id.construction_gm_threshold",
        currency_field="construction_currency_id",
        readonly=False,
    )
    construction_chairman_threshold = fields.Monetary(
        related="company_id.construction_chairman_threshold",
        currency_field="construction_currency_id",
        readonly=False,
    )

from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    # Related Monetary fields need an explicit currency on this model (Odoo 19).
    construction_currency_id = fields.Many2one(
        related="company_id.currency_id",
        readonly=True,
    )
    construction_gm_threshold = fields.Monetary(
        related="company_id.construction_gm_threshold",
        readonly=False,
        currency_field="construction_currency_id",
        string="General Manager Approval Threshold",
    )
    construction_chairman_threshold = fields.Monetary(
        related="company_id.construction_chairman_threshold",
        readonly=False,
        currency_field="construction_currency_id",
        string="Chairman Approval Threshold",
    )

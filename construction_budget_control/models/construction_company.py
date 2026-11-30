from odoo import fields, models


class ConstructionCompany(models.Model):
    _name = "construction.company"
    _description = "Construction Project Company"
    _order = "name"

    name = fields.Char(string="Company Name", required=True)
    code = fields.Char()
    currency_id = fields.Many2one(
        "res.currency",
        string="Default Currency",
        default=lambda self: self.env.company.currency_id,
    )
    active = fields.Boolean(default=True)
    notes = fields.Text()

    _name_uniq = models.Constraint("UNIQUE(name)", "This company already exists.")

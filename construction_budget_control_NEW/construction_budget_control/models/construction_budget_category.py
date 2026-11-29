from odoo import fields, models


class ConstructionBudgetCategory(models.Model):
    _name = "construction.budget.category"
    _description = "Construction Budget Category"
    _order = "sequence, name"

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)

    _name_uniq = models.Constraint("UNIQUE(name)", "This budget category already exists.")

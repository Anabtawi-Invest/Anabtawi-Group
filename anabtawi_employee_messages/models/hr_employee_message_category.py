# -*- coding: utf-8 -*-
from odoo import fields, models


class HrEmployeeMessageCategory(models.Model):
    _name = "hr.employee.message.category"
    _description = "Employee Message Category"
    _order = "sequence, name, id"

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    description = fields.Char(translate=True)

# -*- coding: utf-8 -*-
from odoo import api, fields, models


class ProductTemplate(models.Model):
    _inherit = "product.template"

    deferred_expense_model_id = fields.Many2one(
        "deferred.expense.model",
        string="Deferred Expense Model",
        help="When set, this product's purchase/expense account becomes the model's "
             "prepaid (Deferred Expense) account so vendor bills post prepaid-first. "
             "Recognition then uses the model's expense account on the Expense Board.",
    )

    def _apply_deferred_expense_prepaid_account(self):
        for product in self:
            model = product.deferred_expense_model_id
            if model and model.deferred_expense_account_id:
                # Odoo 15 prepaid-first: bill hits prepaid, not P&L expense
                product.property_account_expense_id = model.deferred_expense_account_id

    @api.onchange("deferred_expense_model_id")
    def _onchange_deferred_expense_model_id(self):
        self._apply_deferred_expense_prepaid_account()

    @api.model_create_multi
    def create(self, vals_list):
        products = super().create(vals_list)
        products.filtered("deferred_expense_model_id")._apply_deferred_expense_prepaid_account()
        return products

    def write(self, vals):
        res = super().write(vals)
        if "deferred_expense_model_id" in vals:
            self.filtered("deferred_expense_model_id")._apply_deferred_expense_prepaid_account()
        return res

# -*- coding: utf-8 -*-
from odoo import api, fields, models


class AccountAccount(models.Model):
    _inherit = "account.account"

    create_deferred_expense = fields.Selection(
        selection=[
            ("no", "No"),
            ("draft", "Create in draft"),
            ("validate", "Create and validate"),
        ],
        string="Automate Deferred Expense",
        default="no",
        help="When a vendor bill (or purchase journal item) is posted on this prepaid account:\n"
             "- No: nothing happens\n"
             "- Create in draft: create a draft Deferred Expense\n"
             "- Create and validate: create, compute the board, and confirm using the selected model",
    )
    deferred_expense_model_id = fields.Many2one(
        "deferred.expense.model",
        string="Deferred Expense Model",
        check_company=True,
        help="Required when Automate Deferred Expense is set to Create and validate.",
    )

    @api.onchange("create_deferred_expense")
    def _onchange_create_deferred_expense(self):
        for account in self:
            if account.create_deferred_expense == "no":
                account.deferred_expense_model_id = False

    @api.onchange("account_type")
    def _onchange_account_type_deferred_expense(self):
        for account in self:
            if account.account_type != "asset_current":
                account.create_deferred_expense = "no"
                account.deferred_expense_model_id = False

# -*- coding: utf-8 -*-
from odoo import fields, models


class DeferredExpenseBoardLine(models.Model):
    _name = "deferred.expense.board.line"
    _description = "Deferred Expense Board Line"
    _order = "date, id"

    deferred_expense_id = fields.Many2one(
        "deferred.expense",
        string="Deferred Expense",
        required=True,
        ondelete="cascade",
        index=True,
    )
    company_id = fields.Many2one(related="deferred_expense_id.company_id", store=True)
    currency_id = fields.Many2one(related="deferred_expense_id.currency_id")
    name = fields.Char(string="Label")
    date = fields.Date(string="Recognition Date", required=True)
    amount = fields.Monetary(string="Amount", required=True)
    move_id = fields.Many2one(
        "account.move",
        string="Journal Entry",
        readonly=True,
        copy=False,
        ondelete="set null",
    )
    move_state = fields.Selection(related="move_id.state", string="Entry Status")

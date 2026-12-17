# -*- coding: utf-8 -*-
from odoo import api, fields, models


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
    name = fields.Char(string="Reference")
    date = fields.Date(string="Expense Date", required=True)
    amount = fields.Monetary(string="Expense", required=True)
    cumulative_expense = fields.Monetary(
        string="Cumulative Expense",
        compute="_compute_board_progress",
    )
    next_period_expense = fields.Monetary(
        string="Next Period Expense",
        compute="_compute_board_progress",
    )
    move_id = fields.Many2one(
        "account.move",
        string="Journal Entry",
        readonly=True,
        copy=False,
        ondelete="set null",
    )
    move_state = fields.Selection(related="move_id.state", string="Status")

    @api.depends(
        "amount",
        "date",
        "deferred_expense_id.original_value",
        "deferred_expense_id.board_line_ids.amount",
        "deferred_expense_id.board_line_ids.date",
    )
    def _compute_board_progress(self):
        cumul_by_line = {}
        book_by_line = {}
        for expense in self.deferred_expense_id:
            currency = expense.currency_id
            running = 0.0
            for line in expense.board_line_ids.sorted(key=lambda item: (item.date, item.id or 0)):
                running += line.amount
                if currency:
                    running = currency.round(running)
                cumul_by_line[line.id] = running
                residual = expense.original_value - running
                book_by_line[line.id] = currency.round(residual) if currency else residual
        for line in self:
            line.cumulative_expense = cumul_by_line.get(line.id, 0.0)
            line.next_period_expense = book_by_line.get(line.id, 0.0)

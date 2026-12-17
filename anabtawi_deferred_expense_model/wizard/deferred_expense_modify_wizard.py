# -*- coding: utf-8 -*-
from odoo import fields, models, _
from odoo.exceptions import UserError


class DeferredExpenseModifyWizard(models.TransientModel):
    _name = "deferred.expense.modify.wizard"
    _description = "Modify Deferred Expense"

    deferred_expense_id = fields.Many2one(
        "deferred.expense",
        required=True,
        ondelete="cascade",
    )
    reason = fields.Char(string="Reason", required=True)
    method_number = fields.Integer(string="Number of Recognitions", required=True)
    method_period = fields.Selection(
        selection=[
            ("1", "Months"),
            ("12", "Years"),
        ],
        string="Period Length",
        required=True,
    )

    def action_modify(self):
        self.ensure_one()
        expense = self.deferred_expense_id
        if expense.state != "open":
            raise UserError(_("You can only modify a running deferred expense."))
        if self.method_number < 1:
            raise UserError(_("Number of Recognitions must be at least 1."))
        expense.message_post(body=_("Modified: %s", self.reason))
        expense._recompute_remaining_board(
            method_number=self.method_number,
            method_period=self.method_period,
        )
        return {"type": "ir.actions.act_window_close"}

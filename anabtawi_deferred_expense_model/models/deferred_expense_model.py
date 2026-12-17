# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class DeferredExpenseModel(models.Model):
    _name = "deferred.expense.model"
    _description = "Deferred Expense Model"
    _order = "name"

    name = fields.Char(required=True, translate=True)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one(
        "res.company",
        required=True,
        default=lambda self: self.env.company,
    )
    deferred_expense_account_id = fields.Many2one(
        "account.account",
        string="Deferred Expense Account",
        required=True,
        check_company=True,
        domain="[('account_type', '=', 'asset_current')]",
        help="Balance sheet (prepaid) account used when posting the bill and for recognition credits.",
    )
    expense_account_id = fields.Many2one(
        "account.account",
        string="Expense Account",
        required=True,
        check_company=True,
        domain="[('account_type', 'in', ('expense', 'expense_direct_cost', 'expense_depreciation'))]",
        help="P&L account used on recognition (Expense Board) entries.",
    )
    journal_id = fields.Many2one(
        "account.journal",
        string="Journal",
        check_company=True,
        domain="[('type', '=', 'general'), ('active', '=', True)]",
        help="If empty, the company deferred expense journal from settings is used.",
    )
    analytic_account_id = fields.Many2one(
        "account.analytic.account",
        string="Analytic Account",
        check_company=True,
    )
    method_number = fields.Integer(
        string="Number of Recognitions",
        default=12,
        required=True,
        help="How many recognition entries to generate on the Expense Board.",
    )
    method_period = fields.Selection(
        selection=[
            ("1", "Months"),
            ("12", "Years"),
        ],
        string="Period Length",
        default="1",
        required=True,
        help="Time between two recognition entries.",
    )
    prorata = fields.Boolean(
        string="Prorata Temporis",
        default=False,
        help="If set, the first recognition amount is computed from the prorata date "
             "to the first recognition date instead of a full period.",
    )
    deferred_expense_ids = fields.One2many(
        "deferred.expense",
        "model_id",
        string="Deferred Expenses",
    )
    deferred_expense_count = fields.Integer(compute="_compute_deferred_expense_count")

    @api.constrains("method_number")
    def _check_method_number(self):
        for model in self:
            if model.method_number < 1:
                raise ValidationError(_("Number of Recognitions must be at least 1."))

    @api.depends("deferred_expense_ids")
    def _compute_deferred_expense_count(self):
        for model in self:
            model.deferred_expense_count = len(model.deferred_expense_ids)

    def action_open_deferred_expenses(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Deferred Expenses using %s", self.name),
            "res_model": "deferred.expense",
            "view_mode": "list,form",
            "domain": [("model_id", "=", self.id)],
            "context": {"default_model_id": self.id},
        }

    def _get_recognition_journal(self):
        self.ensure_one()
        return self.journal_id or self.company_id.deferred_expense_journal_id

    def _get_analytic_distribution(self):
        self.ensure_one()
        if self.analytic_account_id:
            return {str(self.analytic_account_id.id): 100.0}
        return False

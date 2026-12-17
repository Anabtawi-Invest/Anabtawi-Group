# -*- coding: utf-8 -*-
from odoo import fields, models, Command, _
from odoo.exceptions import UserError


class AccountMoveLine(models.Model):
    _inherit = "account.move.line"

    deferred_expense_ids = fields.Many2many(
        "deferred.expense",
        "deferred_expense_move_line_rel",
        "line_id",
        "deferred_expense_id",
        string="Deferred Expenses",
        copy=False,
    )

    def action_create_deferred_expense(self):
        """Create a Deferred Expense from selected purchase journal items (Odoo 15 action)."""
        lines = self.filtered(lambda l: l.parent_state == "posted" and not l.display_type)
        if not lines:
            raise UserError(_("Please select posted journal items."))
        if any(l.account_id.account_type != "asset_current" for l in lines):
            raise UserError(_(
                "Deferred Expenses must be created from Current Asset / prepaid accounts."
            ))
        if len(lines.account_id) > 1:
            raise UserError(_("Please select lines from the same prepaid account."))
        if len(lines.company_id) > 1:
            raise UserError(_("Please select lines from the same company."))

        account = lines.account_id
        company = lines.company_id
        model = account.deferred_expense_model_id
        # Prefer product model if all lines share one
        product_models = lines.product_id.product_tmpl_id.deferred_expense_model_id
        if len(product_models) == 1:
            model = product_models

        journal = (
            (model._get_recognition_journal() if model else False)
            or company.deferred_expense_journal_id
            or self.env["account.journal"].search([
                *self.env["account.journal"]._check_company_domain(company),
                ("type", "=", "general"),
            ], limit=1)
        )
        acquisition = min((m.invoice_date or m.date) for m in lines.move_id)
        vals = {
            "name": lines[0].name or lines[0].move_id.name,
            "company_id": company.id,
            "original_move_line_ids": [Command.set(lines.ids)],
            "deferred_expense_account_id": account.id,
            "original_value": abs(sum(lines.mapped("balance"))),
            "acquisition_date": acquisition,
            "first_recognition_date": acquisition,
            "analytic_distribution": lines[0].analytic_distribution,
            "journal_id": journal.id if journal else False,
            "state": "draft",
        }
        if model:
            vals.update({
                "model_id": model.id,
                "expense_account_id": model.expense_account_id.id,
                "journal_id": (model._get_recognition_journal() or journal).id,
                "method_number": model.method_number,
                "method_period": model.method_period,
                "prorata": model.prorata,
                "prorata_date": acquisition if model.prorata else False,
                "analytic_distribution": model._get_analytic_distribution() or lines[0].analytic_distribution,
            })

        expense = self.env["deferred.expense"].create(vals)
        if model:
            expense._onchange_model_id()
            expense.original_move_line_ids = lines
            expense.original_value = abs(sum(lines.mapped("balance")))

        return {
            "type": "ir.actions.act_window",
            "name": _("Deferred Expense"),
            "res_model": "deferred.expense",
            "res_id": expense.id,
            "view_mode": "form",
            "target": "current",
        }

    def _has_deferred_compatible_account(self):
        """Native date deferral stays for income/revenue; expenses use 15-style documents."""
        self.ensure_one()
        if (
            self.move_id.is_purchase_document(include_receipts=True)
            and self.account_id.internal_group == "expense"
        ):
            return False
        return super()._has_deferred_compatible_account()

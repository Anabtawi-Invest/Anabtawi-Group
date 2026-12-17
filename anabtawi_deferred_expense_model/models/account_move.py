# -*- coding: utf-8 -*-
from odoo import fields, models, Command, _
from odoo.exceptions import UserError


class AccountMove(models.Model):
    _inherit = "account.move"

    deferred_expense_id = fields.Many2one(
        "deferred.expense",
        string="Deferred Expense",
        index=True,
        copy=False,
        ondelete="set null",
        help="Set on recognition journal entries generated from a Deferred Expense document.",
    )

    def action_open_deferred_expense(self):
        self.ensure_one()
        if not self.deferred_expense_id:
            return False
        return {
            "type": "ir.actions.act_window",
            "name": self.deferred_expense_id.display_name,
            "res_model": "deferred.expense",
            "res_id": self.deferred_expense_id.id,
            "view_mode": "form",
            "target": "current",
        }

    def _post(self, soft=True):
        # Re-apply before posting so distribution models cannot drop it,
        # and so the prepaid line never carries analytic.
        linked = self.filtered("deferred_expense_id")
        if linked:
            linked.deferred_expense_id._sync_recognition_analytic(linked)
        posted = super()._post(soft)
        posted.sudo()._auto_create_deferred_expense()
        return posted

    def button_draft(self):
        for move in self:
            linked = self.env["deferred.expense"].sudo().search([
                ("original_move_line_ids.move_id", "=", move.id),
                ("state", "!=", "draft"),
            ], limit=1)
            if linked:
                raise UserError(_(
                    "You cannot reset to draft an entry linked to running deferred expense %(name)s. "
                    "Cancel or reset that deferred expense first.",
                    name=linked.display_name,
                ))
            self.env["deferred.expense"].sudo().search([
                ("original_move_line_ids.move_id", "=", move.id),
                ("state", "=", "draft"),
            ]).unlink()
        return super().button_draft()

    def _generate_deferred_entries(self):
        """Bypass native Odoo 19 expense deferral; keep deferred revenue behavior."""
        self.ensure_one()
        if self.is_purchase_document(include_receipts=True):
            return
        if self.is_entry():
            has_expense_dates = any(
                line.deferred_start_date
                and line.deferred_end_date
                and line.account_id.internal_group == "expense"
                for line in self.line_ids
            )
            has_income_dates = any(
                line.deferred_start_date
                and line.deferred_end_date
                and line.account_id.internal_group == "income"
                for line in self.line_ids
            )
            if has_expense_dates and not has_income_dates:
                return
        return super()._generate_deferred_entries()

    def _auto_create_deferred_expense(self):
        """Odoo 15-style automation when posting to a prepaid account."""
        create_list = []
        auto_validate = []
        DeferredExpense = self.env["deferred.expense"]

        for move in self:
            if not (move.is_purchase_document(include_receipts=True) or move.is_entry()):
                continue
            for line in move.line_ids:
                account = line.account_id
                if not account or account.account_type != "asset_current":
                    continue
                if account.create_deferred_expense == "no":
                    continue
                if line.display_type or line.tax_line_id:
                    continue
                if (line.currency_id or move.currency_id).is_zero(line.balance):
                    continue
                if line.balance <= 0:
                    continue
                existing = DeferredExpense.sudo().search([
                    ("original_move_line_ids", "in", line.ids),
                ], limit=1)
                if existing:
                    continue
                if not line.name and line.product_id:
                    line.name = line.product_id.display_name
                if not line.name:
                    raise UserError(_(
                        "Journal Items of %(account)s should have a label in order to generate a deferred expense.",
                        account=account.display_name,
                    ))

                model = (
                    line.product_id.product_tmpl_id.deferred_expense_model_id
                    or account.deferred_expense_model_id
                )
                if account.create_deferred_expense == "validate" and not model:
                    raise UserError(_(
                        "Please set a Deferred Expense Model on account %(account)s "
                        "(required for Create and validate).",
                        account=account.display_name,
                    ))
                if not model:
                    continue

                journal = model._get_recognition_journal() or move.company_id.deferred_expense_journal_id
                if not journal:
                    raise UserError(_("Please set the deferred expense journal in the accounting settings."))

                acquisition = move.invoice_date or move.date
                create_list.append({
                    "name": line.name,
                    "company_id": line.company_id.id,
                    "original_move_line_ids": [Command.set(line.ids)],
                    "deferred_expense_account_id": account.id,
                    "expense_account_id": model.expense_account_id.id,
                    "journal_id": journal.id,
                    "model_id": model.id,
                    "original_value": abs(line.balance),
                    "acquisition_date": acquisition,
                    "first_recognition_date": acquisition,
                    "method_number": model.method_number,
                    "method_period": model.method_period,
                    "prorata": model.prorata,
                    "prorata_date": acquisition if model.prorata else False,
                    "analytic_distribution": model._get_analytic_distribution() or line.analytic_distribution,
                    "state": "draft",
                })
                auto_validate.append(account.create_deferred_expense == "validate")

        if not create_list:
            return DeferredExpense

        expenses = DeferredExpense.with_context({}).create(create_list)
        for expense, validate in zip(expenses, auto_validate):
            if validate:
                expense.action_compute_deferral()
                expense.action_validate()
            source = expense.original_move_line_ids.move_id[:1]
            if source:
                expense.message_post(body=_(
                    "Deferred expense created from invoice: %s",
                    source._get_html_link(),
                ))
        return expenses

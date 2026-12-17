# -*- coding: utf-8 -*-
import calendar

from dateutil.relativedelta import relativedelta

from odoo import api, fields, models, Command, _
from odoo.exceptions import UserError, ValidationError
from odoo.tools import float_compare, float_is_zero


class DeferredExpense(models.Model):
    _name = "deferred.expense"
    _description = "Deferred Expense"
    _inherit = ["mail.thread", "mail.activity.mixin", "analytic.mixin"]
    _order = "acquisition_date desc, id desc"

    name = fields.Char(string="Deferred Expense Name", required=True, tracking=True)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one(
        "res.company",
        required=True,
        default=lambda self: self.env.company,
        tracking=True,
    )
    currency_id = fields.Many2one(
        "res.currency",
        related="company_id.currency_id",
        store=True,
    )
    state = fields.Selection(
        selection=[
            ("draft", "Draft"),
            ("open", "Running"),
            ("close", "Closed"),
            ("cancelled", "Cancelled"),
        ],
        string="Status",
        default="draft",
        required=True,
        copy=False,
        tracking=True,
    )
    model_id = fields.Many2one(
        "deferred.expense.model",
        string="Model",
        check_company=True,
        tracking=True,
    )
    deferred_expense_account_id = fields.Many2one(
        "account.account",
        string="Deferred Expense Account",
        required=True,
        check_company=True,
        domain="[('account_type', '=', 'asset_current')]",
        tracking=True,
    )
    expense_account_id = fields.Many2one(
        "account.account",
        string="Expense Account",
        check_company=True,
        domain="[('account_type', 'in', ('expense', 'expense_direct_cost', 'expense_depreciation'))]",
        tracking=True,
    )
    journal_id = fields.Many2one(
        "account.journal",
        string="Journal",
        check_company=True,
        domain="[('type', '=', 'general'), ('active', '=', True)]",
        tracking=True,
    )
    original_value = fields.Monetary(
        string="Original Value",
        required=True,
        tracking=True,
    )
    value_residual = fields.Monetary(
        string="Residual Amount to Recognize",
        compute="_compute_value_residual",
        store=True,
    )
    acquisition_date = fields.Date(
        string="Acquisition Date",
        required=True,
        default=fields.Date.context_today,
        tracking=True,
    )
    first_recognition_date = fields.Date(
        string="First Recognition Date",
        required=True,
        default=fields.Date.context_today,
        tracking=True,
    )
    prorata = fields.Boolean(
        string="Prorata Temporis",
        default=False,
        tracking=True,
    )
    prorata_date = fields.Date(
        string="Prorata Date",
        help="Start date used for the first recognition amount when Prorata Temporis is enabled.",
    )
    method_number = fields.Integer(
        string="Number of Recognitions",
        default=12,
        required=True,
        tracking=True,
    )
    method_period = fields.Selection(
        selection=[
            ("1", "Months"),
            ("12", "Years"),
        ],
        string="Period Length",
        default="1",
        required=True,
        tracking=True,
    )
    original_move_line_ids = fields.Many2many(
        "account.move.line",
        "deferred_expense_move_line_rel",
        "deferred_expense_id",
        "line_id",
        string="Related Purchases",
        copy=False,
        check_company=True,
    )
    board_line_ids = fields.One2many(
        "deferred.expense.board.line",
        "deferred_expense_id",
        string="Expense Board",
        copy=False,
    )
    recognition_move_ids = fields.One2many(
        "account.move",
        "deferred_expense_id",
        string="Recognition Entries",
        copy=False,
    )
    entry_count = fields.Integer(compute="_compute_entry_count")
    partner_id = fields.Many2one(
        "res.partner",
        string="Vendor",
        compute="_compute_partner_id",
        store=True,
        readonly=False,
    )

    @api.depends("board_line_ids.move_id", "recognition_move_ids")
    def _compute_entry_count(self):
        for expense in self:
            expense.entry_count = len(expense.recognition_move_ids)

    @api.depends(
        "original_value",
        "board_line_ids.amount",
        "board_line_ids.move_id.state",
    )
    def _compute_value_residual(self):
        for expense in self:
            recognized = sum(
                line.amount
                for line in expense.board_line_ids
                if line.move_id and line.move_id.state == "posted"
            )
            expense.value_residual = expense.currency_id.round(expense.original_value - recognized)

    @api.depends("original_move_line_ids.partner_id")
    def _compute_partner_id(self):
        for expense in self:
            partners = expense.original_move_line_ids.partner_id
            expense.partner_id = partners[:1] if len(partners) <= 1 else False

    @api.onchange("model_id")
    def _onchange_model_id(self):
        for expense in self:
            model = expense.model_id
            if not model:
                continue
            expense.deferred_expense_account_id = model.deferred_expense_account_id
            expense.expense_account_id = model.expense_account_id
            expense.journal_id = model._get_recognition_journal()
            expense.method_number = model.method_number
            expense.method_period = model.method_period
            expense.prorata = model.prorata
            # Keep a bill-line analytic when the model has none.
            distribution = model._get_analytic_distribution()
            if distribution:
                expense.analytic_distribution = distribution
            if not expense.name:
                expense.name = model.name

    @api.onchange("original_move_line_ids")
    def _onchange_original_move_line_ids(self):
        for expense in self:
            lines = expense.original_move_line_ids
            if not lines:
                continue
            if any(line.parent_state != "posted" for line in lines):
                raise UserError(_("All related purchase lines must be posted."))
            accounts = lines.account_id
            if len(accounts) > 1:
                raise UserError(_("All related purchase lines must use the same account."))
            expense.deferred_expense_account_id = accounts
            expense.original_value = abs(sum(lines.mapped("balance")))
            if lines[0].analytic_distribution and not expense.analytic_distribution:
                expense.analytic_distribution = lines[0].analytic_distribution
            if not expense.name:
                expense.name = lines[0].name or lines[0].move_id.name
            dates = lines.move_id.mapped("date")
            if dates:
                expense.acquisition_date = min(dates)
            invoice_dates = lines.move_id.filtered("invoice_date").mapped("invoice_date")
            if invoice_dates:
                expense.acquisition_date = min(invoice_dates)

    @api.onchange("company_id")
    def _onchange_company_id_journal(self):
        for expense in self:
            if expense.journal_id and expense.journal_id.company_id != expense.company_id:
                expense.journal_id = False
            if not expense.journal_id:
                expense.journal_id = (
                    expense.company_id.deferred_expense_journal_id
                    or self.env["account.journal"].search(
                        [
                            *self.env["account.journal"]._check_company_domain(expense.company_id),
                            ("type", "=", "general"),
                        ],
                        limit=1,
                    )
                )

    @api.onchange("prorata", "acquisition_date")
    def _onchange_prorata(self):
        for expense in self:
            if expense.prorata and not expense.prorata_date:
                expense.prorata_date = expense.acquisition_date
            if not expense.prorata:
                expense.prorata_date = False

    @api.constrains("method_number", "original_value", "first_recognition_date", "prorata", "prorata_date")
    def _check_values(self):
        for expense in self:
            if expense.method_number < 1:
                raise ValidationError(_("Number of Recognitions must be at least 1."))
            if float_compare(expense.original_value, 0.0, precision_rounding=expense.currency_id.rounding) <= 0:
                raise ValidationError(_("Original Value must be strictly positive."))
            if expense.prorata and not expense.prorata_date:
                raise ValidationError(_("Please set the Prorata Date when Prorata Temporis is enabled."))
            if expense.prorata and expense.prorata_date > expense.first_recognition_date:
                raise ValidationError(_("Prorata Date cannot be after the First Recognition Date."))

    def action_open_entries(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Recognition Entries"),
            "res_model": "account.move",
            "view_mode": "list,form",
            "domain": [("deferred_expense_id", "=", self.id)],
            "context": {"default_move_type": "entry"},
        }

    def action_select_related_purchases(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Related Purchases"),
            "res_model": "account.move.line",
            "view_mode": "list",
            "domain": [
                ("parent_state", "=", "posted"),
                ("account_id.account_type", "=", "asset_current"),
                ("company_id", "=", self.company_id.id),
                ("debit", ">", 0),
            ],
            "target": "new",
            "context": {
                "deferred_expense_id": self.id,
            },
        }

    def action_compute_deferral(self):
        for expense in self:
            if expense.state != "draft":
                raise UserError(_("You can only compute the deferral board while the deferred expense is in draft."))
            expense._compute_board()
        return True

    def action_validate(self):
        for expense in self:
            expense._validate()
        return True

    def action_set_to_draft(self):
        for expense in self:
            if expense.state not in ("open", "cancelled"):
                raise UserError(_("Only running or cancelled deferred expenses can be reset to draft."))
            posted = expense.board_line_ids.filtered(lambda l: l.move_id.state == "posted")
            if posted:
                raise UserError(_("You cannot reset to draft because some recognition entries are already posted."))
            expense.board_line_ids.move_id.unlink()
            expense.board_line_ids.unlink()
            expense.state = "draft"
        return True

    def action_cancel(self):
        for expense in self:
            if expense.state == "cancelled":
                continue
            draft_moves = expense.board_line_ids.move_id.filtered(lambda m: m.state == "draft")
            draft_moves.unlink()
            expense.board_line_ids.filtered(lambda l: not l.move_id).unlink()
            for line in expense.board_line_ids.filtered(lambda l: l.move_id.state == "posted"):
                line.move_id = False
            expense.state = "cancelled"
        return True

    def action_close(self):
        for expense in self:
            if expense.state != "open":
                raise UserError(_("Only running deferred expenses can be closed."))
            if not float_is_zero(expense.value_residual, precision_rounding=expense.currency_id.rounding):
                raise UserError(_("You can only close a deferred expense when the residual amount is zero."))
            expense.state = "close"
        return True

    def action_save_model(self):
        self.ensure_one()
        analytic_account_id = False
        if self.analytic_distribution and len(self.analytic_distribution) == 1:
            key = next(iter(self.analytic_distribution))
            # Keys can be "12" or "12,34" for distribution combinations
            if "," not in str(key):
                analytic_account_id = int(key)
        model = self.env["deferred.expense.model"].create({
            "name": self.name,
            "company_id": self.company_id.id,
            "deferred_expense_account_id": self.deferred_expense_account_id.id,
            "expense_account_id": self.expense_account_id.id,
            "journal_id": self.journal_id.id,
            "method_number": self.method_number,
            "method_period": self.method_period,
            "prorata": self.prorata,
            "analytic_account_id": analytic_account_id,
        })
        self.model_id = model
        return {
            "type": "ir.actions.act_window",
            "name": _("Deferred Expense Model"),
            "res_model": "deferred.expense.model",
            "res_id": model.id,
            "view_mode": "form",
            "target": "current",
        }

    def action_modify(self):
        self.ensure_one()
        if self.state != "open":
            raise UserError(_("You can only modify a running deferred expense."))
        return {
            "type": "ir.actions.act_window",
            "name": _("Modify Deferred Expense"),
            "res_model": "deferred.expense.modify.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {
                "default_deferred_expense_id": self.id,
                "default_method_number": self.method_number,
                "default_method_period": self.method_period,
            },
        }

    def _period_delta(self):
        self.ensure_one()
        if self.method_period == "12":
            return relativedelta(years=1)
        return relativedelta(months=1)

    def _month_end(self, date_value):
        last_day = calendar.monthrange(date_value.year, date_value.month)[1]
        return date_value.replace(day=last_day)

    def _shift_recognition_date(self, current_date, anchor_date):
        """Next recognition date.

        Adding months with dateutil turns 31 Jan into 28 Feb and then keeps
        the 28th (Mar 28, Apr 28, ...). When the first recognition date is a
        month-end, every later date stays on the last day of its month, as in
        Odoo 15. A mid-month anchor keeps that day, clamped to short months.
        """
        self.ensure_one()
        nxt = current_date + self._period_delta()
        if not anchor_date:
            return nxt
        if anchor_date == self._month_end(anchor_date):
            return self._month_end(nxt)
        last_day = calendar.monthrange(nxt.year, nxt.month)[1]
        return nxt.replace(day=min(anchor_date.day, last_day))

    def _analytic_for_expense_line(self):
        """Analytic distribution that belongs on the expense account only.

        The document value wins. If it is empty, the model analytic is used
        so recognition entries still receive it.
        """
        self.ensure_one()
        distribution = self.analytic_distribution or {}
        cleaned = {
            key: value
            for key, value in distribution.items()
            if key != "__update__"
        }
        if cleaned:
            return cleaned
        if self.model_id:
            return self.model_id._get_analytic_distribution() or False
        return False

    def _sync_recognition_analytic(self, moves=None):
        """Put analytic on the expense line and clear it from the prepaid line.

        Odoo 19 recomputes analytic distribution on miscellaneous entries from
        distribution models, and a distribution on both sides cancels out in
        analytic reports. Re-apply after that recompute, before posting.
        """
        for expense in self:
            analytic = expense._analytic_for_expense_line()
            if analytic and not expense.analytic_distribution:
                expense.analytic_distribution = analytic
            if moves is None:
                recognition_moves = expense.recognition_move_ids
            else:
                recognition_moves = moves.filtered(
                    lambda move: move.deferred_expense_id == expense
                )
            recognition_moves = recognition_moves.filtered(lambda move: move.state != "cancel")
            for line in recognition_moves.line_ids:
                target = analytic if line.account_id == expense.expense_account_id else False
                current = line.analytic_distribution or False
                if current == target:
                    continue
                if line.parent_state == "posted":
                    # Rebuild analytic items on the expense line and drop them
                    # from the prepaid line.
                    line.write({"analytic_distribution": target})
                else:
                    line.with_context(skip_analytic_sync=True).write({
                        "analytic_distribution": target,
                    })

    def _expected_board_dates(self):
        self.ensure_one()
        anchor = self.first_recognition_date
        dates = []
        date = anchor
        for _index in range(len(self.board_line_ids)):
            dates.append(date)
            date = self._shift_recognition_date(date, anchor)
        return dates

    def _realign_open_board_dates(self):
        """Move draft recognition dates onto the month-end schedule.

        Posted entries are left unchanged.
        """
        for expense in self:
            if not expense.first_recognition_date or not expense.board_line_ids:
                continue
            lines = expense.board_line_ids.sorted(key=lambda line: (line.date, line.id))
            for line, new_date in zip(lines, expense._expected_board_dates()):
                if line.move_id and line.move_id.state == "posted":
                    continue
                if line.date != new_date:
                    line.date = new_date
                move = line.move_id
                if move and move.state == "draft" and move.date != new_date:
                    move.date = new_date

    def _full_period_days(self, reference_date):
        """Approximate Odoo 15 period length in days for prorata (30 days/month)."""
        self.ensure_one()
        if self.method_period == "12":
            return 360
        return 30

    def _compute_board_amounts(self):
        self.ensure_one()
        total = self.original_value
        n = self.method_number
        currency = self.currency_id
        if n < 1:
            return []
        if n == 1:
            return [currency.round(total)]

        amounts = []
        if self.prorata and self.prorata_date and self.prorata_date < self.first_recognition_date:
            period_days = float(self._full_period_days(self.first_recognition_date))
            used_days = float((self.first_recognition_date - self.prorata_date).days)
            used_days = max(1.0, min(used_days, period_days))
            full_amount = total / float(n)
            first_amount = currency.round(full_amount * used_days / period_days)
            amounts.append(first_amount)
            remaining = total - first_amount
            remaining_periods = n - 1
            regular = remaining / float(remaining_periods)
            for i in range(remaining_periods):
                if i == remaining_periods - 1:
                    amounts.append(currency.round(remaining - sum(amounts[1:])))
                else:
                    amounts.append(currency.round(regular))
        else:
            regular = total / float(n)
            for i in range(n):
                if i == n - 1:
                    amounts.append(currency.round(total - sum(amounts)))
                else:
                    amounts.append(currency.round(regular))
        if amounts:
            amounts[-1] = currency.round(total - sum(amounts[:-1]))
        return amounts

    def _compute_board(self):
        self.ensure_one()
        self.board_line_ids.filtered(lambda l: not l.move_id).unlink()
        if self.board_line_ids:
            raise UserError(_("Remove existing recognition entries before recomputing the board."))

        amounts = self._compute_board_amounts()
        anchor = self.first_recognition_date
        date = anchor
        lines_vals = []
        for index, amount in enumerate(amounts, start=1):
            lines_vals.append({
                "deferred_expense_id": self.id,
                "name": _("%(name)s: Recognition %(index)s/%(total)s", name=self.name, index=index, total=len(amounts)),
                "date": date,
                "amount": amount,
            })
            date = self._shift_recognition_date(date, anchor)
        self.env["deferred.expense.board.line"].create(lines_vals)

    def _prepare_recognition_move_vals(self, board_line):
        self.ensure_one()
        amount = board_line.amount
        ref = board_line.name or _("Deferral of %s", self.name)
        # Analytic stays on the P&L expense line only. The prepaid counterpart
        # must not carry it, otherwise analytic amounts cancel out.
        analytic = self._analytic_for_expense_line()
        return {
            "move_type": "entry",
            "ref": ref,
            "date": board_line.date,
            "journal_id": self.journal_id.id,
            "company_id": self.company_id.id,
            "partner_id": self.partner_id.id,
            "auto_post": "at_date",
            "deferred_expense_id": self.id,
            "line_ids": [
                Command.create({
                    "name": ref,
                    "account_id": self.expense_account_id.id,
                    "debit": amount if amount > 0 else 0.0,
                    "credit": -amount if amount < 0 else 0.0,
                    "partner_id": self.partner_id.id,
                    "analytic_distribution": analytic,
                }),
                Command.create({
                    "name": ref,
                    "account_id": self.deferred_expense_account_id.id,
                    "debit": -amount if amount < 0 else 0.0,
                    "credit": amount if amount > 0 else 0.0,
                    "partner_id": self.partner_id.id,
                }),
            ],
        }

    def _create_recognition_moves(self):
        self.ensure_one()
        Move = self.env["account.move"]
        for board_line in self.board_line_ids.filtered(lambda l: not l.move_id):
            move = Move.create(self._prepare_recognition_move_vals(board_line))
            board_line.move_id = move.id
            # Soft-post so past/today dates post, future stay draft with auto_post.
            # _post reapplies analytic on the expense line only.
            move._post(soft=True)

    def unlink(self):
        for expense in self:
            if expense.state not in ("draft", "cancelled"):
                raise UserError(_("You can only delete draft or cancelled deferred expenses."))
            expense.board_line_ids.move_id.unlink()
        return super().unlink()

    def _validate(self):
        self.ensure_one()
        if self.state != "draft":
            raise UserError(_("Only draft deferred expenses can be confirmed."))
        if not self.expense_account_id:
            raise UserError(_("Please set the Expense Account."))
        if not self.journal_id:
            raise UserError(_("Please set the recognition journal."))
        if not self.board_line_ids:
            self._compute_board()
        if not self.board_line_ids:
            raise UserError(_("Please compute the deferral board before confirming."))
        self._create_recognition_moves()
        residual = self.currency_id.round(
            self.original_value - sum(self.board_line_ids.mapped("amount"))
        )
        if not float_is_zero(residual, precision_rounding=self.currency_id.rounding):
            raise UserError(_("The Expense Board total does not match the Original Value."))
        # Refresh residual after soft-post (past dates may already be posted)
        self.invalidate_recordset(["value_residual"])
        self.state = "open" if not float_is_zero(self.value_residual, precision_rounding=self.currency_id.rounding) else "close"

    def _recompute_remaining_board(self, method_number=None, method_period=None):
        """Used by modify wizard: drop unposted board lines and rebuild residual schedule."""
        self.ensure_one()
        if method_number:
            self.method_number = method_number
        if method_period:
            self.method_period = method_period

        posted_lines = self.board_line_ids.filtered(lambda l: l.move_id.state == "posted")
        draft_lines = self.board_line_ids - posted_lines
        draft_lines.move_id.unlink()
        draft_lines.unlink()

        residual = self.value_residual
        if float_is_zero(residual, precision_rounding=self.currency_id.rounding):
            self.state = "close"
            return

        # Temporarily compute board for residual only
        original_value = self.original_value
        self.original_value = residual
        first_date = self.first_recognition_date
        anchor = first_date
        if posted_lines:
            last_date = max(posted_lines.mapped("date"))
            self.first_recognition_date = self._shift_recognition_date(last_date, anchor)
        # Remaining recognitions
        already = len(posted_lines)
        remaining_count = max(1, self.method_number - already)
        saved_number = self.method_number
        self.method_number = remaining_count
        saved_prorata = self.prorata
        self.prorata = False
        amounts = self._compute_board_amounts()
        date = self.first_recognition_date
        lines_vals = []
        for index, amount in enumerate(amounts, start=1):
            lines_vals.append({
                "deferred_expense_id": self.id,
                "name": _(
                    "%(name)s: Recognition %(index)s/%(total)s",
                    name=self.name,
                    index=already + index,
                    total=already + len(amounts),
                ),
                "date": date,
                "amount": amount,
            })
            date = self._shift_recognition_date(date, anchor)
        self.env["deferred.expense.board.line"].create(lines_vals)
        self._create_recognition_moves()
        self.original_value = original_value
        self.method_number = saved_number
        self.prorata = saved_prorata
        self.first_recognition_date = first_date
        self.state = "open"

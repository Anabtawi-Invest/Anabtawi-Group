# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError


class AnalyticCostCenterTree(models.AbstractModel):
    _name = "analytic.cost.center.tree"
    _description = "Analytic Cost Center Tree"

    @api.model
    def get_tree(self, company_id=False, date_from=False, date_to=False, include_archived=True):
        """Return the analytic plan tree and posted debit / credit / balance for one company."""
        self._check_access()
        companies = self.env.user.company_ids.sorted(lambda c: (c.sequence, c.name or "", c.id))
        if not companies:
            raise AccessError(_("You have no company available for this report."))

        selected = int(company_id or 0)
        if selected not in companies.ids:
            selected = self.env.company.id if self.env.company in companies else companies[0].id
        company = companies.browse(selected)

        date_from = self._as_date(date_from, _("From date"))
        date_to = self._as_date(date_to, _("To date"))
        if date_from and date_to and date_from > date_to:
            raise UserError(_("The from date must be on or before the to date."))

        self.env.flush_all()
        # Record rules follow the companies in the session switcher. The report
        # company is chosen here, so read plans and accounts across every company
        # this user is allowed to open, then keep the selected company in Python.
        report_env = self.env(context=dict(self.env.context, allowed_company_ids=list(companies.ids)))
        balances = self._posted_balances(company.id, date_from, date_to)
        rows = report_env["analytic.cost.center.tree"]._build_rows(company, balances, bool(include_archived))
        currency = company.currency_id
        return {
            "company_id": company.id,
            "companies": [{"id": c.id, "name": c.name} for c in companies],
            "date_from": fields.Date.to_string(date_from) if date_from else False,
            "date_to": fields.Date.to_string(date_to) if date_to else False,
            "include_archived": bool(include_archived),
            "currency": {
                "symbol": currency.symbol or "",
                "position": currency.position or "after",
                "decimals": currency.decimal_places,
            },
            "counts": {
                "plans": sum(1 for row in rows if row["node_type"] == "plan"),
                "accounts": sum(1 for row in rows if row["node_type"] == "account"),
            },
            "rows": rows,
        }

    def _check_access(self):
        user = self.env.user
        if user.has_group("base.group_system"):
            return
        if user.has_group("account.group_account_readonly") or user.has_group("account.group_account_invoice"):
            return
        raise AccessError(_("You are not allowed to open the analytic cost center tree."))

    def _as_date(self, value, label):
        if not value:
            return None
        try:
            return fields.Date.to_date(value)
        except (TypeError, ValueError) as error:
            raise UserError(_("%s is not a valid date.") % label) from error

    def _posted_balances(self, company_id, date_from, date_to):
        """Map analytic account id -> (debit, credit, posted journal item count).

        A distribution key may list several accounts separated by commas
        (one account per analytic plan). Each of those accounts receives the
        same percentage of the journal item, which is how Odoo posts it.
        """
        where = [
            "aml.parent_state = 'posted'",
            "aml.company_id = %s",
            "aml.analytic_distribution IS NOT NULL",
            "COALESCE(aml.display_type, '') NOT IN ('line_section', 'line_note')",
            "btrim(aid.id) ~ '^[0-9]+$'",
        ]
        params = [company_id]
        if date_from:
            where.append("aml.date >= %s")
            params.append(date_from)
        if date_to:
            where.append("aml.date <= %s")
            params.append(date_to)
        self.env.cr.execute(
            """
            SELECT analytic_id,
                   COALESCE(SUM(debit_part), 0),
                   COALESCE(SUM(credit_part), 0),
                   COUNT(DISTINCT move_line_id)
              FROM (
                    SELECT btrim(aid.id)::int AS analytic_id,
                           aml.id AS move_line_id,
                           aml.debit * (
                               CASE
                                   WHEN btrim(d.pct) ~ '^-?[0-9]+(\\.[0-9]+)?$'
                                   THEN btrim(d.pct)::numeric
                                   ELSE 0
                               END
                           ) / 100.0 AS debit_part,
                           aml.credit * (
                               CASE
                                   WHEN btrim(d.pct) ~ '^-?[0-9]+(\\.[0-9]+)?$'
                                   THEN btrim(d.pct)::numeric
                                   ELSE 0
                               END
                           ) / 100.0 AS credit_part
                      FROM account_move_line aml
                     CROSS JOIN LATERAL jsonb_each_text(aml.analytic_distribution::jsonb) AS d(k, pct)
                     CROSS JOIN LATERAL regexp_split_to_table(d.k, ',') AS aid(id)
                     WHERE """
            + " AND ".join(where)
            + """
                   ) distributed
             GROUP BY analytic_id
            """,
            tuple(params),
        )
        return {
            row[0]: (float(row[1] or 0.0), float(row[2] or 0.0), int(row[3] or 0))
            for row in self.env.cr.fetchall()
        }

    def _build_rows(self, company, balances, include_archived):
        Account = self.env["account.analytic.account"]
        if include_archived:
            Account = Account.with_context(active_test=False)
        accounts = Account.search([
            ("plan_id", "!=", False),
            "|",
            ("company_id", "=", False),
            ("company_id", "=", company.id),
        ])
        plans = self.env["account.analytic.plan"].search([])
        has_sequence = "sequence" in self.env["account.analytic.plan"]._fields
        currency = company.currency_id

        children_by_parent = {}
        for plan in plans:
            children_by_parent.setdefault(plan.parent_id.id or False, []).append(plan)

        def plan_sort(plan):
            sequence = plan.sequence if has_sequence else 10
            return (sequence or 0, plan.name or "", plan.id)

        for siblings in children_by_parent.values():
            siblings.sort(key=plan_sort)

        accounts_by_plan = {}
        for account in accounts:
            accounts_by_plan.setdefault(account.plan_id.id, []).append(account)
        for grouped in accounts_by_plan.values():
            grouped.sort(key=lambda account: (account.code or "", account.name or "", account.id))

        rounded = {}
        for account in accounts:
            debit, credit, line_count = balances.get(account.id, (0.0, 0.0, 0))
            rounded[account.id] = (currency.round(debit), currency.round(credit), line_count)

        visible = set()

        def mark(plan):
            shown = bool(accounts_by_plan.get(plan.id))
            for child in children_by_parent.get(plan.id, []):
                if mark(child):
                    shown = True
            if shown:
                visible.add(plan.id)
            return shown

        for root in children_by_parent.get(False, []):
            mark(root)

        totals = {}

        def compute(plan):
            debit = credit = 0.0
            line_count = 0
            for account in accounts_by_plan.get(plan.id, []):
                account_debit, account_credit, account_lines = rounded[account.id]
                debit += account_debit
                credit += account_credit
                line_count += account_lines
            for child in children_by_parent.get(plan.id, []):
                if child.id in visible:
                    child_debit, child_credit, child_lines = compute(child)
                    debit += child_debit
                    credit += child_credit
                    line_count += child_lines
            totals[plan.id] = (currency.round(debit), currency.round(credit), line_count)
            return totals[plan.id]

        for root in children_by_parent.get(False, []):
            if root.id in visible:
                compute(root)

        rows = []

        def emit(plan, parent_key):
            child_plans = [child for child in children_by_parent.get(plan.id, []) if child.id in visible]
            direct_accounts = accounts_by_plan.get(plan.id, [])
            debit, credit, line_count = totals[plan.id]
            key = "plan:%s" % plan.id
            rows.append({
                "key": key,
                "parent_key": parent_key,
                "node_type": "plan",
                "record_id": plan.id,
                "name": plan.name or "",
                "code": False,
                "active": True,
                "company_name": False,
                "debit": debit,
                "credit": credit,
                "balance": currency.round(debit - credit),
                "line_count": line_count,
                "has_children": bool(child_plans or direct_accounts),
            })
            for child in child_plans:
                emit(child, key)
            for account in direct_accounts:
                account_debit, account_credit, account_lines = rounded[account.id]
                rows.append({
                    "key": "account:%s" % account.id,
                    "parent_key": key,
                    "node_type": "account",
                    "record_id": account.id,
                    "name": account.name or "",
                    "code": account.code or False,
                    "active": bool(account.active),
                    "company_name": account.company_id.name or _("All companies"),
                    "debit": account_debit,
                    "credit": account_credit,
                    "balance": currency.round(account_debit - account_credit),
                    "line_count": account_lines,
                    "has_children": False,
                })

        for root in children_by_parent.get(False, []):
            if root.id in visible:
                emit(root, False)
        return rows

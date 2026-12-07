# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import api, fields, models
from odoo.tools import format_date

DASHBOARD_STATES = ("valid", "expiring", "expired", "renewal", "no_expiry")
CRITICAL_DAYS = 7
ALERT_PERIOD_DAYS = 30
UPCOMING_LIMIT = 10


class ComplianceDocument(models.Model):
    _inherit = "compliance.document"

    @api.model
    def get_dashboard_data(self, company_ids=None, scope="all"):
        """Everything the Compliance dashboard shows, limited to what the user may read."""
        today = fields.Date.context_today(self)
        companies = self.env.companies
        if company_ids:
            companies = companies.filtered(lambda c: c.id in company_ids)
        has_employee_scope = "employee_id" in self._fields

        domain = [("company_id", "in", companies.ids), ("state", "!=", "renewed")]
        if has_employee_scope and scope == "employee":
            domain.append(("employee_id", "!=", False))
        elif has_employee_scope and scope == "company":
            domain.append(("employee_id", "=", False))

        state_labels = dict(self._fields["state"]._description_selection(self.env))
        counts = dict.fromkeys(DASHBOARD_STATES, 0)
        for state, count in self._read_group(domain, ["state"], ["__count"]):
            if state in counts:
                counts[state] = count
        total = sum(counts.values())

        critical_end = fields.Date.to_string(today + timedelta(days=CRITICAL_DAYS))
        today_str = fields.Date.to_string(today)
        week_domain = [
            ("state", "!=", "renewal"),
            ("expiry_date", ">=", today_str),
            ("expiry_date", "<=", critical_end),
        ]
        critical_week = self.search_count(domain + week_domain)
        critical_domain = domain + [
            "|",
            ("state", "=", "expired"),
            "&", "&",
            ("state", "!=", "renewal"),
            ("expiry_date", ">=", today_str),
            ("expiry_date", "<=", critical_end),
        ]

        return {
            "today": today_str,
            "companies": [{"id": c.id, "name": c.name} for c in self.env.companies],
            "selected_company_ids": companies.ids,
            "has_employee_scope": has_employee_scope,
            "scope": scope,
            "domain": domain,
            "critical_domain": critical_domain,
            "critical_days": CRITICAL_DAYS,
            "critical_week": critical_week,
            "states": [
                {"key": key, "label": state_labels[key], "count": counts[key]}
                for key in DASHBOARD_STATES
            ],
            "total": total,
            "score": self._dashboard_score(counts),
            "breakdown": self._dashboard_breakdown(domain),
            "alerts": self._dashboard_alerts(domain, today),
            "alert_period_days": ALERT_PERIOD_DAYS,
            "upcoming": self._dashboard_upcoming(domain, today),
        }

    @api.model
    def _dashboard_score(self, counts):
        """Share of documents with an expiry date that are valid or being renewed."""
        dated = sum(counts.values()) - counts["no_expiry"]
        healthy = counts["valid"] + counts["renewal"]
        value = round(100 * healthy / dated) if dated else 100
        if value >= 80:
            rating = "good"
        elif value >= 50:
            rating = "fair"
        else:
            rating = "poor"
        return {"value": value, "rating": rating, "dated": dated}

    @api.model
    def _dashboard_breakdown(self, domain):
        labels = dict(self._fields["category"]._description_selection(self.env))
        rows = {}
        for category, state, count in self._read_group(
            domain, ["category", "state"], ["__count"]
        ):
            row = rows.setdefault(category or "other", dict.fromkeys(DASHBOARD_STATES, 0))
            if state in row:
                row[state] += count
        result = []
        for category, row in rows.items():
            total = sum(row.values())
            dated = total - row["no_expiry"]
            healthy = row["valid"] + row["renewal"]
            result.append({
                "key": category,
                "label": labels.get(category, category),
                "total": total,
                "counts": row,
                "percent": round(100 * healthy / dated) if dated else 100,
            })
        result.sort(key=lambda r: r["total"], reverse=True)
        return result

    @api.model
    def _dashboard_alerts(self, domain, today):
        since = today - timedelta(days=ALERT_PERIOD_DAYS)
        visible_ids = self.search(domain).ids
        counts = {"reminder": 0, "escalation": 0, "expired": 0}
        if visible_ids:
            for kind, count in self.env["compliance.notification.log"].sudo()._read_group(
                [("document_id", "in", visible_ids), ("date", ">=", since)],
                ["kind"],
                ["__count"],
            ):
                counts[kind] = count
        return counts

    @api.model
    def _dashboard_upcoming(self, domain, today):
        docs = self.search(
            domain + [("expiry_date", ">=", fields.Date.to_string(today))],
            order="expiry_date, id",
            limit=UPCOMING_LIMIT,
        )
        state_labels = dict(self._fields["state"]._description_selection(self.env))
        has_employee = "employee_id" in self._fields
        rows = []
        for doc in docs.sudo():
            holder = doc.employee_id.name if has_employee and doc.employee_id else doc.company_id.name
            rows.append({
                "id": doc.id,
                "name": doc.name,
                "type": doc.type_id.name,
                "holder": holder,
                "expiry_date": format_date(self.env, doc.expiry_date),
                "days_left": (doc.expiry_date - today).days,
                "responsible": doc.responsible_id.name or "",
                "state": doc.state,
                "state_label": state_labels.get(doc.state, doc.state),
            })
        return rows

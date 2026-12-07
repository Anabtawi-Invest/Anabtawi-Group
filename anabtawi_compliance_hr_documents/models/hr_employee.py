# -*- coding: utf-8 -*-
import logging

from odoo import api, fields, models

from .compliance_document_type import SYNC_KEY

_logger = logging.getLogger(__name__)


class HrEmployee(models.Model):
    _inherit = "hr.employee"

    compliance_document_count = fields.Integer(
        string="Compliance",
        compute="_compute_compliance_document_count",
        groups="hr.group_hr_user",
    )

    def _compute_compliance_document_count(self):
        counts = dict(
            self.env["compliance.document"].sudo()._read_group(
                [("employee_id", "in", self.ids), ("state", "!=", "renewed")],
                ["employee_id"],
                ["__count"],
            )
        )
        for employee in self:
            employee.compliance_document_count = counts.get(employee, 0)

    def write(self, vals):
        res = super().write(vals)
        if "active" in vals:
            docs = (
                self.env["compliance.document"]
                .sudo()
                .with_context(active_test=False, **{SYNC_KEY: True})
                .search([
                    ("employee_id", "in", self.ids),
                    ("active", "!=", bool(vals["active"])),
                ])
            )
            docs.write({"active": bool(vals["active"])})
        return res

    def action_open_compliance_documents(self):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "anabtawi_compliance_hr_documents.action_compliance_employee_document"
        )
        action["domain"] = [("employee_id", "=", self.id)]
        action["context"] = {
            "default_employee_id": self.id,
            "search_default_filter_current": 1,
        }
        return action

    @api.model
    def _cron_notify_employee_document_expiries(self):
        """Employee document reminders are sent by Compliance Documents."""
        _logger.info(
            "Employee document expiry reminders are handled by Compliance Documents."
        )

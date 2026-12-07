# -*- coding: utf-8 -*-
from odoo import fields, models

COMPLIANCE_GROUPS = (
    "anabtawi_compliance_documents.group_compliance_owner,"
    "anabtawi_compliance_documents.group_compliance_readonly"
)


class FleetVehicle(models.Model):
    _inherit = "fleet.vehicle"

    compliance_document_ids = fields.One2many(
        "compliance.document",
        "vehicle_id",
        string="Compliance Documents",
        groups=COMPLIANCE_GROUPS,
    )
    compliance_document_count = fields.Integer(
        string="Compliance Documents",
        compute="_compute_compliance_document_count",
        groups=COMPLIANCE_GROUPS,
    )

    def _compute_compliance_document_count(self):
        counts = dict(
            self.env["compliance.document"]._read_group(
                [("vehicle_id", "in", self.ids), ("state", "!=", "renewed")],
                ["vehicle_id"],
                ["__count"],
            )
        )
        for vehicle in self:
            vehicle.compliance_document_count = counts.get(vehicle, 0)

    def action_view_compliance_documents(self):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "anabtawi_compliance_documents.action_compliance_document"
        )
        action["domain"] = [("vehicle_id", "=", self.id)]
        action["context"] = {
            "default_vehicle_id": self.id,
            "default_company_id": self.company_id.id or self.env.company.id,
        }
        return action

# -*- coding: utf-8 -*-
from odoo import api, models

from .compliance_document_type import SYNC_KEY


class HrHealthDocumentType(models.Model):
    _inherit = "hr.health.document.type"

    @api.model_create_multi
    def create(self, vals_list):
        hr_types = super().create(vals_list)
        if not self.env.context.get(SYNC_KEY):
            for hr_type in hr_types:
                hr_type._get_compliance_type()
        return hr_types

    def _get_compliance_type(self):
        """Return the Compliance type of this employee document type, creating it if needed."""
        self.ensure_one()
        ComplianceType = (
            self.env["compliance.document.type"]
            .sudo()
            .with_context(active_test=False, **{SYNC_KEY: True})
        )
        compliance_type = ComplianceType.search(
            [("hr_document_type_id", "=", self.id)], limit=1
        )
        if compliance_type:
            return compliance_type
        compliance_type = ComplianceType.create({
            "name": self.with_context(lang="en_US").name,
            "category": "employee",
            "hr_document_type_id": self.id,
            "sequence": 100 + (self.sequence or 0),
            "escalation1_target": "dept_manager",
            "escalation2_target": "none",
            "expired_target": "dept_manager",
        })
        translations = {}
        for lang, _name in self.env["res.lang"].get_installed():
            if lang == "en_US":
                continue
            value = self.with_context(lang=lang).name
            if value:
                translations[lang] = value
        if translations:
            compliance_type.update_field_translations("name", translations)
        return compliance_type

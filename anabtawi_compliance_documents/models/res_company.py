# -*- coding: utf-8 -*-
from odoo import Command, api, fields, models

GROUP_MANAGER = "anabtawi_compliance_documents.group_compliance_manager"
GROUP_READONLY = "anabtawi_compliance_documents.group_compliance_readonly"


class ResCompany(models.Model):
    _inherit = "res.company"

    compliance_gm_user_id = fields.Many2one(
        "res.users",
        string="Compliance General Manager",
        domain=[("share", "=", False)],
        help="Receives General Manager escalations for this company.",
    )
    compliance_manager_user_id = fields.Many2one(
        "res.users",
        string="Compliance Manager",
        domain=[("share", "=", False)],
        help="Receives every escalation and the weekly summary for this company.",
    )

    def _assign_compliance_company_groups(self):
        """GM gets read-only access, Compliance Manager gets manager access."""
        manager_group = self.env.ref(GROUP_MANAGER, raise_if_not_found=False)
        readonly_group = self.env.ref(GROUP_READONLY, raise_if_not_found=False)
        if not manager_group or not readonly_group:
            return
        managers = self.mapped("compliance_manager_user_id").filtered(
            lambda u: not u.has_group(GROUP_MANAGER)
        )
        if managers:
            manager_group.sudo().write({"user_ids": [Command.link(u.id) for u in managers]})
        gms = self.mapped("compliance_gm_user_id").filtered(
            lambda u: not u.has_group(GROUP_READONLY)
        )
        if gms:
            readonly_group.sudo().write({"user_ids": [Command.link(u.id) for u in gms]})

    def write(self, vals):
        res = super().write(vals)
        if {"compliance_gm_user_id", "compliance_manager_user_id"} & set(vals):
            self._assign_compliance_company_groups()
        return res

    @api.model_create_multi
    def create(self, vals_list):
        companies = super().create(vals_list)
        companies._assign_compliance_company_groups()
        return companies

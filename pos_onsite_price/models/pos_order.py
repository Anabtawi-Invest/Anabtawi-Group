# -*- coding: utf-8 -*-
from odoo import api, fields, models


class PosOrder(models.Model):
    _inherit = "pos.order"

    is_onsite_order = fields.Boolean(
        string="On-Site Order",
        default=False,
        help="True when the cashier chose On Site or Cutting (skips pledge).",
    )
    onsite_service_type = fields.Selection(
        selection=[
            ("on_site", "On Site"),
            ("cutting", "Cutting"),
            ("none", "Pledge"),
        ],
        string="On-Site Service Type",
        help="Cashier choice from the on-site pricing popup.",
    )
    onsite_price_overridden = fields.Boolean(
        string="Manager Price Override",
        default=False,
        help="True when the branch manager authorized a custom price per kilo.",
    )
    onsite_configured_price_per_kilo = fields.Float(
        string="Configured Price Per Kilo",
        digits="Product Price",
        help="Range price per kilo before any manager override.",
    )
    onsite_override_price_per_kilo = fields.Float(
        string="Override Price Per Kilo",
        digits="Product Price",
        help="Manager price per kilo applied to listed On-Site / Cutting products.",
    )
    onsite_override_manager_id = fields.Many2one(
        "hr.employee",
        string="Override Manager",
        help="Branch manager who authorized the kilo-price override.",
    )

    @api.model
    def _load_pos_data_fields(self, config):
        fields_list = super()._load_pos_data_fields(config)
        # Core pos.order returns [] meaning "load all fields". Keep that so
        # inherited fields (e.g. sh_pos_order_analytic_account) stay available.
        if not fields_list:
            return fields_list
        for fname in (
            "is_onsite_order",
            "onsite_service_type",
            "onsite_price_overridden",
            "onsite_configured_price_per_kilo",
            "onsite_override_price_per_kilo",
            "onsite_override_manager_id",
        ):
            if fname not in fields_list:
                fields_list.append(fname)
        return fields_list

    def _include_in_pledge_closing_summary(self):
        self.ensure_one()
        if self.is_onsite_order or self.onsite_service_type in ("on_site", "cutting"):
            return False
        return super()._include_in_pledge_closing_summary()

    def _is_site_service_pledge_blocked(self):
        self.ensure_one()
        if self.is_onsite_order or self.onsite_service_type in ("on_site", "cutting"):
            return True
        parent = super()
        method = getattr(parent, "_is_site_service_pledge_blocked", None)
        if callable(method):
            return method()
        return False

from odoo import _, api, fields, models


class ConstructionVendor(models.Model):
    _name = "construction.vendor"
    _description = "Construction Vendor / Subcontractor"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "name"

    name = fields.Char(string="Vendor / Subcontractor", required=True, tracking=True)
    code = fields.Char(string="Vendor Code", tracking=True)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one("res.company", default=lambda self: self.env.company, required=True)

    contact_name = fields.Char(string="Contact Person")
    phone = fields.Char()
    mobile = fields.Char()
    email = fields.Char()
    website = fields.Char()
    vat = fields.Char(string="Tax ID / Commercial Reg.")
    street = fields.Char()
    street2 = fields.Char()
    city = fields.Char()
    state_id = fields.Many2one("res.country.state", string="State")
    zip = fields.Char(string="ZIP")
    country_id = fields.Many2one("res.country", string="Country")
    notes = fields.Text(string="Notes / Payment Instructions")

    offer_ids = fields.One2many("construction.rfq.offer", "vendor_id", string="Offers")
    po_ids = fields.One2many("construction.po", "vendor_id", string="Purchase Orders")
    offer_count = fields.Integer(compute="_compute_counts")
    po_count = fields.Integer(compute="_compute_counts")

    @api.depends("offer_ids", "po_ids")
    def _compute_counts(self):
        for vendor in self:
            vendor.offer_count = len(vendor.offer_ids)
            vendor.po_count = len(vendor.po_ids)

    def action_view_offers(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Offers"),
            "res_model": "construction.rfq.offer",
            "view_mode": "list,form",
            "domain": [("vendor_id", "=", self.id)],
        }

    def action_view_pos(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Purchase Orders"),
            "res_model": "construction.po",
            "view_mode": "list,form",
            "domain": [("vendor_id", "=", self.id)],
        }

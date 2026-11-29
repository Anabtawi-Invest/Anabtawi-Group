from odoo import _, api, fields, models
from odoo.exceptions import UserError


class ConstructionPo(models.Model):
    _name = "construction.po"
    _description = "Construction Purchase Order"
    _inherit = ["construction.approval.mixin"]
    _order = "id desc"

    name = fields.Char(string="PO Number", readonly=True, copy=False, default=lambda self: _("New"))
    state = fields.Selection(
        selection_add=[("approved",), ("received", "Received"), ("paid", "Paid")],
        ondelete={"received": "set default", "paid": "set default"},
    )
    rfq_id = fields.Many2one("construction.rfq", string="RFQ", required=True, readonly=True,
                             ondelete="restrict", index=True)
    offer_id = fields.Many2one("construction.rfq.offer", string="Approved Offer", readonly=True, ondelete="restrict")
    project_id = fields.Many2one(related="rfq_id.project_id", store=True, index=True)
    budget_line_id = fields.Many2one(related="rfq_id.budget_line_id", string="Budget Category", store=True, index=True)
    company_id = fields.Many2one(related="rfq_id.company_id", store=True)
    project_company_id = fields.Many2one(related="rfq_id.project_company_id", store=True)
    currency_id = fields.Many2one(related="rfq_id.currency_id")
    vendor_id = fields.Many2one("construction.vendor", string="Vendor", required=True, tracking=True)
    amount = fields.Monetary(string="PO Amount", required=True, tracking=True)
    offer_amount = fields.Monetary(related="offer_id.amount", string="Offer Amount")
    date = fields.Date(string="PO Date", default=fields.Date.context_today)
    requested_by = fields.Many2one("res.users", default=lambda self: self.env.user)
    description = fields.Char(string="Subject")
    rfq_line_ids = fields.One2many(related="rfq_id.line_ids", string="Items")
    quote_file = fields.Binary(related="offer_id.quote_file", string="Vendor Quotation")
    quote_filename = fields.Char(related="offer_id.quote_filename")
    delivery_time = fields.Char(string="Delivery / Duration")
    payment_terms = fields.Char()
    notes = fields.Text(string="Terms & Notes")

    budget_available = fields.Monetary(string="Budget Available", compute="_compute_budget_available",
                                       help="Remaining amount on the budget line, not counting this PO.")
    received_date = fields.Date(readonly=True, copy=False, tracking=True)
    received_by = fields.Many2one("res.users", readonly=True, copy=False)
    paid_date = fields.Date(readonly=True, copy=False, tracking=True)
    paid_by = fields.Many2one("res.users", readonly=True, copy=False)
    payment_reference = fields.Char(tracking=True, copy=False)

    @api.depends("budget_line_id", "state", "amount")
    def _compute_budget_available(self):
        for po in self:
            po.budget_available = (
                po.budget_line_id.get_available(exclude_po=po._origin) if po.budget_line_id else 0.0
            )

    @api.model_create_multi
    def create(self, vals_list):
        offers = self.env["construction.rfq.offer"]
        for vals in vals_list:
            if vals.get("name", _("New")) == _("New"):
                vals["name"] = self.env["ir.sequence"].next_by_code("construction.po") or _("New")
            offer = offers.browse(vals.get("offer_id"))
            if offer:
                vals.setdefault("delivery_time", offer.delivery_time)
                vals.setdefault("payment_terms", offer.payment_terms)
        return super().create(vals_list)

    def write(self, vals):
        protected = {"amount", "vendor_id"}
        if protected & set(vals) and self.filtered(lambda p: p.state not in ("draft", "rejected")):
            raise UserError(_("Amount and vendor can only be changed while the PO is in Draft."))
        return super().write(vals)

    # ------------------------------------------------------------------
    # Approval hooks
    # ------------------------------------------------------------------
    def _get_protected_fields(self):
        return super()._get_protected_fields() | {
            "received_date", "received_by", "paid_date", "paid_by", "rfq_id", "offer_id",
        }

    def _get_approval_amount(self):
        return self.amount

    def _get_submit_states(self):
        return ("draft",)

    def _check_before_submit(self):
        if self.rfq_id.state != "approved":
            raise UserError(_("The vendor selection on RFQ %s must be approved first.", self.rfq_id.name))
        if self.project_id.state != "approved":
            raise UserError(_("Project '%s' budget is not approved (it may be under revision).",
                              self.project_id.display_name))
        if self.amount <= 0:
            raise UserError(_("The PO amount must be greater than zero."))
        available = self.budget_line_id.get_available(exclude_po=self)
        if self.amount > available:
            raise UserError(_(
                "This PO (%(amount)s) exceeds the remaining budget for '%(cat)s' "
                "(%(available)s available). Submission is blocked.",
                amount=self.amount, cat=self.budget_line_id.category_id.name, available=available,
            ))

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def action_mark_received(self):
        for po in self:
            if po.state != "approved":
                raise UserError(_("Only approved POs can be marked as received."))
            po._write_state({"state": "received", "received_date": fields.Date.context_today(po),
                      "received_by": self.env.uid})
            po.message_post(body=_("Marked as received by %s.", self.env.user.name))
        return True

    def action_mark_paid(self):
        if not self.env.user.has_group("construction_budget_control.group_construction_accounting"):
            raise UserError(_("Only Accounting approvers can mark a PO as paid."))
        for po in self:
            if po.state not in ("approved", "received"):
                raise UserError(_("Only approved or received POs can be marked as paid."))
            po._write_state({"state": "paid", "paid_date": fields.Date.context_today(po), "paid_by": self.env.uid})
            po.message_post(body=_("Marked as paid by %s.", self.env.user.name))
        return True

    def action_cancel(self):
        is_manager = self.env.user.has_group("construction_budget_control.group_construction_manager")
        for po in self:
            if po.state == "paid":
                raise UserError(_("A paid PO cannot be cancelled."))
            if po.state in ("approved", "received") and not is_manager:
                raise UserError(_("Only Construction Administrators can cancel an approved PO."))
        return super().action_cancel()

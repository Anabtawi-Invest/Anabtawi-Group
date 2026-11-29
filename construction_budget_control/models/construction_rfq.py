from odoo import Command, _, api, fields, models
from odoo.exceptions import UserError


class ConstructionRfq(models.Model):
    _name = "construction.rfq"
    _description = "Construction Request for Quotation"
    _inherit = ["construction.approval.mixin"]
    _order = "id desc"

    name = fields.Char(string="Reference", readonly=True, copy=False, default=lambda self: _("New"))
    title = fields.Char(string="Subject", required=True, tracking=True)
    state = fields.Selection(
        selection_add=[("draft",), ("sent", "Collecting Offers")],
        ondelete={"sent": "set default"},
    )
    project_id = fields.Many2one(
        "construction.project", string="Project", required=True, tracking=True, index=True,
        domain="[('state', '=', 'approved')]",
    )
    budget_line_id = fields.Many2one(
        "construction.budget.line", string="Budget Category", required=True, tracking=True,
        domain="[('project_id', '=', project_id)]",
    )
    company_id = fields.Many2one(related="project_id.company_id", store=True)
    project_company_id = fields.Many2one(related="project_id.project_company_id", store=True)
    currency_id = fields.Many2one(related="project_id.currency_id")
    requested_by = fields.Many2one("res.users", default=lambda self: self.env.user, tracking=True)
    date = fields.Date(string="RFQ Date", default=fields.Date.context_today)
    deadline = fields.Date(string="Offers Deadline", tracking=True)
    description = fields.Html(string="Scope / Requirements")

    line_ids = fields.One2many("construction.rfq.line", "rfq_id", string="Items", copy=True)
    vendor_ids = fields.Many2many("construction.vendor", string="Invited Vendors")
    offer_ids = fields.One2many("construction.rfq.offer", "rfq_id", string="Offers")
    offer_count = fields.Integer(compute="_compute_offer_count")

    selected_offer_id = fields.Many2one(
        "construction.rfq.offer", string="Selected Offer", tracking=True, copy=False,
        domain="[('rfq_id', '=', id)]",
    )
    selected_vendor_id = fields.Many2one(related="selected_offer_id.vendor_id", string="Selected Vendor", store=True)
    selected_amount = fields.Monetary(related="selected_offer_id.amount", string="Selected Amount", store=True)
    selection_reason = fields.Text(string="Why this offer?", tracking=True)

    budget_available = fields.Monetary(string="Budget Available", compute="_compute_budget_available",
                                       help="Remaining amount on the budget line, not counting this RFQ.")
    po_ids = fields.One2many("construction.po", "rfq_id", string="Purchase Orders")
    po_count = fields.Integer(compute="_compute_po_count")
    has_active_po = fields.Boolean(compute="_compute_po_count")

    @api.depends("offer_ids")
    def _compute_offer_count(self):
        for rfq in self:
            rfq.offer_count = len(rfq.offer_ids)

    @api.depends("po_ids", "po_ids.state")
    def _compute_po_count(self):
        for rfq in self:
            rfq.po_count = len(rfq.po_ids)
            rfq.has_active_po = bool(rfq.po_ids.filtered(lambda p: p.state != "cancelled"))

    @api.depends("budget_line_id", "state", "selected_amount")
    def _compute_budget_available(self):
        for rfq in self:
            rfq.budget_available = (
                rfq.budget_line_id.get_available(exclude_rfq=rfq._origin) if rfq.budget_line_id else 0.0
            )

    @api.depends("name", "title")
    def _compute_display_name(self):
        for rfq in self:
            rfq.display_name = "%s - %s" % (rfq.name, rfq.title) if rfq.title else (rfq.name or "")

    @api.onchange("project_id")
    def _onchange_project_id(self):
        if self.budget_line_id and self.budget_line_id.project_id != self.project_id:
            self.budget_line_id = False

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name", _("New")) == _("New"):
                vals["name"] = self.env["ir.sequence"].next_by_code("construction.rfq") or _("New")
        records = super().create(vals_list)
        records._check_project_approved()
        return records

    def _check_project_approved(self):
        for rfq in self:
            if rfq.project_id.state != "approved":
                raise UserError(_("Project '%s' must have an approved budget before RFQs can be created "
                                  "or submitted.", rfq.project_id.display_name))
            if rfq.budget_line_id.project_id != rfq.project_id:
                raise UserError(_("The budget category must belong to the selected project."))

    def write(self, vals):
        locked_fields = {"project_id", "budget_line_id", "selected_offer_id"}
        if locked_fields & set(vals) and self.filtered(lambda r: r.state not in ("draft", "sent")):
            raise UserError(_("Project, budget category and selected offer cannot change after submission."))
        res = super().write(vals)
        if {"project_id", "budget_line_id"} & set(vals):
            self._check_project_approved()
        return res

    # ------------------------------------------------------------------
    # Approval hooks
    # ------------------------------------------------------------------
    def _get_approval_amount(self):
        return self.selected_amount

    def _get_submit_states(self):
        return ("sent",)

    def _get_reset_state(self):
        return "sent" if self.state == "rejected" else "draft"

    def _check_before_submit(self):
        self._check_project_approved()
        if not self.selected_offer_id:
            raise UserError(_("Select the winning offer before submitting."))
        if self.selected_amount <= 0:
            raise UserError(_("The selected offer amount must be greater than zero."))
        available = self.budget_line_id.get_available(exclude_rfq=self)
        if self.selected_amount > available:
            raise UserError(_(
                "The selected offer (%(amount)s) exceeds the remaining budget for '%(cat)s' "
                "(%(available)s available). Submission is blocked.",
                amount=self.selected_amount, cat=self.budget_line_id.category_id.name, available=available,
            ))

    def _on_approved(self):
        for rfq in self:
            rfq.message_post(body=_("Vendor selection approved. Project Manager can now create the Purchase Order."))
            if rfq.requested_by:
                rfq.activity_schedule(
                    "mail.mail_activity_data_todo",
                    user_id=rfq.requested_by.id,
                    summary=_("Create Purchase Order"),
                    note=_("Vendor selection on %s is approved. Click Create PO to issue the Purchase Order.", rfq.name),
                )

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def action_send(self):
        for rfq in self:
            if rfq.state != "draft":
                raise UserError(_("Only draft RFQs can be sent."))
            rfq._check_project_approved()
            if not rfq.vendor_ids:
                raise UserError(_("Add at least one invited vendor."))
            rfq._write_state({"state": "sent"})
            rfq.message_post(body=_("RFQ sent to vendors: %s", ", ".join(rfq.vendor_ids.mapped("name"))))
        return True

    def action_back_to_draft(self):
        for rfq in self:
            if rfq.state != "sent":
                raise UserError(_("Only RFQs collecting offers can go back to draft."))
            rfq._write_state({"state": "draft"})
        return True

    def action_cancel(self):
        if self.po_ids.filtered(lambda p: p.state != "cancelled"):
            raise UserError(_("Cancel the related Purchase Order first."))
        return super().action_cancel()

    def action_view_offers(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Offers"),
            "res_model": "construction.rfq.offer",
            "view_mode": "list,form",
            "domain": [("rfq_id", "=", self.id)],
            "context": {"default_rfq_id": self.id},
        }

    def action_view_pos(self):
        self.ensure_one()
        action = {
            "type": "ir.actions.act_window",
            "name": _("Purchase Orders"),
            "res_model": "construction.po",
            "context": {"create": False},
        }
        if len(self.po_ids) == 1:
            action.update(view_mode="form", res_id=self.po_ids.id)
        else:
            action.update(view_mode="list,form", domain=[("rfq_id", "=", self.id)])
        return action

    def action_print_rfq(self):
        return self.env.ref("construction_budget_control.action_report_construction_rfq").report_action(self)

    def action_create_po(self):
        self.ensure_one()
        if self.state != "approved":
            raise UserError(_("A Purchase Order can only be created after the vendor selection is approved."))
        if self.po_ids.filtered(lambda p: p.state != "cancelled"):
            raise UserError(_("An active Purchase Order already exists for this RFQ."))
        offer = self.selected_offer_id
        line_vals = []
        if self.line_ids:
            single = len(self.line_ids) == 1
            for line in self.line_ids:
                qty = line.quantity or 1.0
                unit_price = (offer.amount / qty) if (single and offer) else 0.0
                line_vals.append(Command.create({
                    "sequence": line.sequence,
                    "name": line.name,
                    "quantity": qty,
                    "uom": line.uom or "Unit",
                    "unit_price": unit_price,
                    "notes": line.notes,
                }))
        else:
            line_vals.append(Command.create({
                "name": self.title or (offer.vendor_id.name if offer else self.name),
                "quantity": 1.0,
                "uom": "Unit",
                "unit_price": offer.amount if offer else 0.0,
            }))
        po = self.env["construction.po"].create({
            "rfq_id": self.id,
            "offer_id": offer.id if offer else False,
            "vendor_id": offer.vendor_id.id if offer else False,
            "amount": offer.amount if offer else 0.0,
            "description": self.title,
            "requested_by": self.env.uid,
            "line_ids": line_vals,
        })
        self.message_post(body=_("Purchase Order %s created by %s.", po.name, self.env.user.name))
        return {
            "type": "ir.actions.act_window",
            "name": _("Purchase Order"),
            "res_model": "construction.po",
            "view_mode": "form",
            "res_id": po.id,
        }


class ConstructionRfqLine(models.Model):
    _name = "construction.rfq.line"
    _description = "Construction RFQ Item"
    _order = "rfq_id, sequence, id"

    sequence = fields.Integer(default=10)
    rfq_id = fields.Many2one("construction.rfq", required=True, ondelete="cascade", index=True)
    name = fields.Char(string="Description", required=True)
    quantity = fields.Float(default=1.0)
    uom = fields.Char(string="Unit", default="Unit")
    notes = fields.Char()


class ConstructionRfqOffer(models.Model):
    _name = "construction.rfq.offer"
    _description = "Construction Vendor Offer"
    _inherit = ["mail.thread"]
    _order = "amount, id"

    rfq_id = fields.Many2one("construction.rfq", string="RFQ", required=True, ondelete="cascade", index=True)
    rfq_state = fields.Selection(related="rfq_id.state", string="RFQ Status")
    project_id = fields.Many2one(related="rfq_id.project_id", store=True)
    company_id = fields.Many2one(related="rfq_id.company_id", store=True)
    currency_id = fields.Many2one(related="rfq_id.currency_id")
    vendor_id = fields.Many2one("construction.vendor", string="Vendor", required=True, tracking=True)
    amount = fields.Monetary(string="Offer Amount", required=True, tracking=True)
    offer_date = fields.Date(default=fields.Date.context_today)
    validity_date = fields.Date(string="Valid Until")
    delivery_time = fields.Char(string="Delivery / Duration")
    payment_terms = fields.Char()
    quote_file = fields.Binary(string="Quotation File", attachment=True)
    quote_filename = fields.Char()
    notes = fields.Text()
    is_selected = fields.Boolean(compute="_compute_is_selected", string="Selected")

    @api.depends("rfq_id.selected_offer_id")
    def _compute_is_selected(self):
        for offer in self:
            offer.is_selected = bool(offer.id) and offer.rfq_id.selected_offer_id.id == offer.id

    @api.depends("vendor_id", "amount", "rfq_id")
    def _compute_display_name(self):
        for offer in self:
            offer.display_name = "%s - %s" % (offer.rfq_id.name or "", offer.vendor_id.name or "")

    def _check_rfq_editable(self):
        for offer in self:
            if offer.rfq_id.state not in ("draft", "sent"):
                raise UserError(_("Offers can only be changed while the RFQ is collecting offers."))

    @api.model_create_multi
    def create(self, vals_list):
        offers = super().create(vals_list)
        offers._check_rfq_editable()
        for offer in offers:
            if offer.vendor_id not in offer.rfq_id.vendor_ids:
                offer.rfq_id.vendor_ids = [Command.link(offer.vendor_id.id)]
        return offers

    def write(self, vals):
        if set(vals) - {"message_main_attachment_id"}:
            self._check_rfq_editable()
        return super().write(vals)

    def unlink(self):
        self._check_rfq_editable()
        return super().unlink()

    def action_select(self):
        self.ensure_one()
        if self.rfq_id.state != "sent":
            raise UserError(_("An offer can only be selected while the RFQ is collecting offers."))
        self.rfq_id.selected_offer_id = self
        self.rfq_id.message_post(body=_("Offer from %(vendor)s (%(amount)s) selected by %(user)s.",
                                        vendor=self.vendor_id.name, amount=self.amount,
                                        user=self.env.user.name))
        return True

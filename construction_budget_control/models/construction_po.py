from odoo import Command, _, api, fields, models
from odoo.exceptions import UserError


class ConstructionPo(models.Model):
    _name = "construction.po"
    _description = "Construction Purchase Order"
    _inherit = ["construction.approval.mixin"]
    _order = "id desc"

    name = fields.Char(string="PO Number", readonly=True, copy=False, default=lambda self: _("New"))
    state = fields.Selection(
        selection_add=[
            ("approved",),
            ("partially_paid", "Partially Paid"),
            ("received", "Received"),
            ("paid", "Paid"),
            ("closed", "Closed"),
        ],
        ondelete={
            "partially_paid": "set default",
            "received": "set default",
            "paid": "set default",
            "closed": "set default",
        },
    )
    rfq_id = fields.Many2one(
        "construction.rfq", string="RFQ", required=True,
        ondelete="restrict", index=True, domain="[('state', '=', 'approved')]",
    )
    offer_id = fields.Many2one("construction.rfq.offer", string="Approved Offer", readonly=True, ondelete="restrict")
    project_id = fields.Many2one(related="rfq_id.project_id", store=True, index=True)
    project_company_id = fields.Many2one(related="rfq_id.project_company_id", store=True)
    budget_line_id = fields.Many2one(related="rfq_id.budget_line_id", string="Budget Category", store=True, index=True)
    company_id = fields.Many2one(related="rfq_id.company_id", store=True)
    currency_id = fields.Many2one(related="rfq_id.currency_id")
    vendor_id = fields.Many2one("construction.vendor", string="Vendor", required=True, tracking=True)
    amount = fields.Monetary(string="PO Amount", required=True, tracking=True)
    offer_amount = fields.Monetary(related="offer_id.amount", string="Offer Amount")
    date = fields.Date(string="PO Date", default=fields.Date.context_today)
    requested_by = fields.Many2one("res.users", default=lambda self: self.env.user)
    description = fields.Char(string="Subject")
    rfq_line_ids = fields.One2many(related="rfq_id.line_ids", string="RFQ Items")
    line_ids = fields.One2many("construction.po.line", "po_id", string="PO Items", copy=True)

    payment_request_ids = fields.One2many("construction.payment.request", "po_id", string="Payment Requests")
    payment_request_count = fields.Integer(compute="_compute_payment_totals")
    requested_amount = fields.Monetary(string="Requested", compute="_compute_payment_totals", store=True)
    paid_amount = fields.Monetary(string="Paid", compute="_compute_payment_totals", store=True)
    remaining_to_pay = fields.Monetary(string="Remaining to Pay", compute="_compute_payment_totals", store=True)

    invoice_ids = fields.One2many("construction.po.invoice", "po_id", string="Vendor Invoices")
    invoice_count = fields.Integer(compute="_compute_invoice_count", store=True)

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
    closed_date = fields.Date(readonly=True, copy=False, tracking=True)
    closed_by = fields.Many2one("res.users", readonly=True, copy=False)

    @api.depends("budget_line_id", "state", "amount")
    def _compute_budget_available(self):
        for po in self:
            po.budget_available = (
                po.budget_line_id.get_available(exclude_po=po._origin) if po.budget_line_id else 0.0
            )

    @api.depends("payment_request_ids.state", "payment_request_ids.amount", "amount")
    def _compute_payment_totals(self):
        for po in self:
            reqs = po.payment_request_ids
            po.payment_request_count = len(reqs)
            active = reqs.filtered(lambda r: r.state not in ("rejected", "cancelled"))
            paid = reqs.filtered(lambda r: r.state == "paid")
            po.requested_amount = sum(active.mapped("amount"))
            po.paid_amount = sum(paid.mapped("amount"))
            po.remaining_to_pay = max(0.0, po.amount - po.paid_amount)

    @api.depends("invoice_ids")
    def _compute_invoice_count(self):
        for po in self:
            po.invoice_count = len(po.invoice_ids)

    @api.onchange("rfq_id")
    def _onchange_rfq_id(self):
        if not self.rfq_id:
            return
        offer = self.rfq_id.selected_offer_id
        if offer:
            self.offer_id = offer
            self.vendor_id = offer.vendor_id
            self.amount = offer.amount
            self.delivery_time = offer.delivery_time
            self.payment_terms = offer.payment_terms
        self.description = self.rfq_id.title
        if not self.line_ids and self.rfq_id.line_ids:
            single = len(self.rfq_id.line_ids) == 1
            cmds = []
            for line in self.rfq_id.line_ids:
                qty = line.quantity or 1.0
                unit_price = (offer.amount / qty) if (single and offer) else 0.0
                cmds.append(Command.create({
                    "sequence": line.sequence,
                    "name": line.name,
                    "quantity": qty,
                    "uom": line.uom or "Unit",
                    "unit_price": unit_price,
                    "notes": line.notes,
                }))
            self.line_ids = cmds

    @api.model_create_multi
    def create(self, vals_list):
        offers = self.env["construction.rfq.offer"]
        rfqs = self.env["construction.rfq"]
        for vals in vals_list:
            if vals.get("name", _("New")) == _("New"):
                vals["name"] = self.env["ir.sequence"].next_by_code("construction.po") or _("New")
            rfq = rfqs.browse(vals.get("rfq_id"))
            if rfq and not vals.get("offer_id") and rfq.selected_offer_id:
                vals["offer_id"] = rfq.selected_offer_id.id
            offer = offers.browse(vals.get("offer_id"))
            if offer:
                vals.setdefault("vendor_id", offer.vendor_id.id)
                vals.setdefault("delivery_time", offer.delivery_time)
                vals.setdefault("payment_terms", offer.payment_terms)
        return super().create(vals_list)

    def write(self, vals):
        protected = {"amount", "vendor_id", "rfq_id", "offer_id"}
        if (
            not self.env.context.get("construction_workflow_write")
            and protected & set(vals)
            and self.filtered(lambda p: p.state not in ("draft", "rejected"))
        ):
            raise UserError(_("RFQ, amount and vendor can only be changed while the PO is in Draft."))
        return super().write(vals)

    # ------------------------------------------------------------------
    # Approval hooks (Accounting only for POs)
    # ------------------------------------------------------------------
    def _uses_multi_stage_thresholds(self):
        return False

    def _get_protected_fields(self):
        return super()._get_protected_fields() | {
            "received_date", "received_by", "paid_date", "paid_by", "closed_date", "closed_by",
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
        if not self.line_ids:
            raise UserError(_("Add at least one PO item so payments can be requested per item."))
        lines_total = sum(self.line_ids.mapped("amount"))
        if lines_total <= 0:
            raise UserError(_("Enter the unit price/amount for the PO items before submitting."))
        if abs(lines_total - self.amount) > 0.01:
            raise UserError(_(
                "The sum of PO items (%(lines)s) must match the PO Amount (%(po)s).",
                lines=lines_total, po=self.amount,
            ))
        available = self.budget_line_id.get_available(exclude_po=self)
        if self.amount > available:
            raise UserError(_(
                "This PO (%(amount)s) exceeds the remaining budget for '%(cat)s' "
                "(%(available)s available). Submission is blocked.",
                amount=self.amount, cat=self.budget_line_id.category_id.name, available=available,
            ))

    # ------------------------------------------------------------------
    # Payment & Closing Actions
    # ------------------------------------------------------------------
    def _update_payment_state(self):
        for po in self:
            if po.state not in ("approved", "partially_paid", "paid"):
                continue
            paid = sum(po.payment_request_ids.filtered(lambda r: r.state == "paid").mapped("amount"))
            if paid >= po.amount - 0.01 and po.amount > 0:
                po._write_state({
                    "state": "paid",
                    "paid_date": po.paid_date or fields.Date.context_today(po),
                    "paid_by": po.paid_by.id or self.env.uid,
                })
            elif paid > 0:
                po._write_state({"state": "partially_paid"})
            else:
                po._write_state({"state": "approved"})

    def action_mark_received(self):
        for po in self:
            if po.state not in ("approved", "partially_paid", "paid"):
                raise UserError(_("Only approved POs can be marked as received."))
            po._write_state({"received_date": fields.Date.context_today(po), "received_by": self.env.uid})
            po.message_post(body=_("Marked as received by %s.", self.env.user.name))
        return True

    def action_close(self):
        is_manager = self.env.user.has_group("construction_budget_control.group_construction_manager")
        for po in self:
            if po.state not in ("approved", "partially_paid", "received", "paid"):
                raise UserError(_("Only approved or paid Purchase Orders can be closed."))
            if po.state != "paid" and po.paid_amount < po.amount - 0.01 and not is_manager:
                raise UserError(_("All PO payments must be completed before closing this Purchase Order."))
            if not po.invoice_ids or not any(inv.invoice_file for inv in po.invoice_ids):
                raise UserError(_("You must attach at least one vendor invoice before closing this Purchase Order."))
            inv_total = sum(po.invoice_ids.mapped("amount"))
            if po.paid_amount > 0 and inv_total + 0.01 < po.paid_amount:
                raise UserError(_(
                    "Total attached invoice amount (%(inv)s) is less than the paid amount (%(paid)s). "
                    "Please enter the invoice amounts covering all payments before closing.",
                    inv=inv_total, paid=po.paid_amount,
                ))
            po._write_state({
                "state": "closed",
                "closed_date": fields.Date.context_today(po),
                "closed_by": self.env.uid,
            })
            po.message_post(body=_("Purchase Order closed by %s.", self.env.user.name))
        return True

    def action_print_po(self):
        return self.env.ref("construction_budget_control.action_report_construction_po").report_action(self)

    def action_view_payment_requests(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Payment Requests"),
            "res_model": "construction.payment.request",
            "view_mode": "list,form",
            "domain": [("po_id", "=", self.id)],
            "context": {"default_po_id": self.id},
        }

    def action_cancel(self):
        is_manager = self.env.user.has_group("construction_budget_control.group_construction_manager")
        for po in self:
            if po.state in ("paid", "closed"):
                raise UserError(_("A paid or closed PO cannot be cancelled."))
            if po.payment_request_ids.filtered(lambda r: r.state == "paid"):
                raise UserError(_("A PO with paid payment requests cannot be cancelled."))
            if po.state in ("approved", "partially_paid", "received") and not is_manager:
                raise UserError(_("Only Construction Administrators can cancel an approved PO."))
        return super().action_cancel()


class ConstructionPoLine(models.Model):
    _name = "construction.po.line"
    _description = "Construction Purchase Order Item"
    _order = "po_id, sequence, id"

    sequence = fields.Integer(default=10)
    po_id = fields.Many2one("construction.po", required=True, ondelete="cascade", index=True)
    po_state = fields.Selection(related="po_id.state")
    currency_id = fields.Many2one(related="po_id.currency_id")
    name = fields.Char(string="Description", required=True)
    quantity = fields.Float(default=1.0, required=True)
    uom = fields.Char(string="Unit", default="Unit")
    unit_price = fields.Monetary(string="Unit Price", default=0.0)
    amount = fields.Monetary(string="Subtotal", compute="_compute_amount", store=True)
    notes = fields.Char()

    payment_request_ids = fields.One2many("construction.payment.request", "po_line_id", string="Payment Requests")
    requested_amount = fields.Monetary(string="Requested", compute="_compute_payment_amounts")
    paid_amount = fields.Monetary(string="Paid", compute="_compute_payment_amounts")
    remaining_amount = fields.Monetary(string="Remaining", compute="_compute_payment_amounts")
    available_to_request = fields.Monetary(string="Available to Request", compute="_compute_payment_amounts")

    @api.depends("quantity", "unit_price")
    def _compute_amount(self):
        for line in self:
            line.amount = (line.quantity or 0.0) * (line.unit_price or 0.0)

    @api.depends("amount", "payment_request_ids.state", "payment_request_ids.amount")
    def _compute_payment_amounts(self):
        for line in self:
            active = line.payment_request_ids.filtered(lambda r: r.state not in ("rejected", "cancelled"))
            paid = line.payment_request_ids.filtered(lambda r: r.state == "paid")
            line.requested_amount = sum(active.mapped("amount"))
            line.paid_amount = sum(paid.mapped("amount"))
            line.remaining_amount = max(0.0, line.amount - line.paid_amount)
            line.available_to_request = max(0.0, line.amount - line.requested_amount)

    def action_request_payment(self):
        self.ensure_one()
        if self.po_id.state not in ("approved", "partially_paid"):
            raise UserError(_("Purchase Order must be Approved before requesting payment."))
        if self.available_to_request <= 0:
            raise UserError(_("The full amount for '%s' has already been requested or paid.", self.name))
        return {
            "type": "ir.actions.act_window",
            "name": _("Request Payment"),
            "res_model": "construction.payment.request",
            "view_mode": "form",
            "context": {
                "default_po_id": self.po_id.id,
                "default_po_line_id": self.id,
                "default_amount": self.available_to_request,
            },
        }


class ConstructionPoInvoice(models.Model):
    _name = "construction.po.invoice"
    _description = "Construction PO Vendor Invoice"
    _order = "invoice_date desc, id desc"

    po_id = fields.Many2one("construction.po", required=True, ondelete="cascade", index=True)
    currency_id = fields.Many2one(related="po_id.currency_id")
    name = fields.Char(string="Invoice Number", required=True)
    invoice_date = fields.Date(string="Invoice Date", default=fields.Date.context_today, required=True)
    amount = fields.Monetary(string="Invoice Amount")
    invoice_file = fields.Binary(string="Invoice File", required=True, attachment=True)
    invoice_filename = fields.Char()
    notes = fields.Char()

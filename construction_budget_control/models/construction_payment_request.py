from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

PAYMENT_STATES = [
    ("draft", "Draft"),
    ("accounting", "Pending Accounting"),
    ("approved", "Approved"),
    ("paid", "Paid"),
    ("rejected", "Rejected"),
    ("cancelled", "Cancelled"),
]


class ConstructionPaymentRequest(models.Model):
    _name = "construction.payment.request"
    _description = "Construction PO Item Payment Request"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "id desc"

    name = fields.Char(string="Reference", readonly=True, copy=False, default=lambda self: _("New"))
    state = fields.Selection(PAYMENT_STATES, string="Status", default="draft", required=True, readonly=True,
                             tracking=True, copy=False, index=True)
    po_id = fields.Many2one(
        "construction.po", string="Purchase Order", required=True, ondelete="restrict", index=True,
        domain="[('state', 'in', ('approved', 'partially_paid'))]",
    )
    po_line_id = fields.Many2one(
        "construction.po.line", string="PO Item", required=True, ondelete="restrict", index=True,
        domain="[('po_id', '=', po_id)]",
    )
    project_id = fields.Many2one(related="po_id.project_id", store=True, index=True)
    project_company_id = fields.Many2one(related="po_id.project_company_id", store=True)
    budget_line_id = fields.Many2one(related="po_id.budget_line_id", string="Budget Category", store=True)
    vendor_id = fields.Many2one(related="po_id.vendor_id", store=True, index=True)
    company_id = fields.Many2one(related="po_id.company_id", store=True)
    currency_id = fields.Many2one(related="po_id.currency_id")

    item_total = fields.Monetary(related="po_line_id.amount", string="Item Total")
    item_remaining = fields.Monetary(related="po_line_id.remaining_amount", string="Item Remaining")
    amount = fields.Monetary(string="Requested Amount", required=True, tracking=True)
    request_date = fields.Date(string="Request Date", default=fields.Date.context_today, required=True)
    requested_by = fields.Many2one("res.users", string="Requested By", default=lambda self: self.env.user, tracking=True)
    notes = fields.Text(string="Work / Milestone Notes")

    approved_by = fields.Many2one("res.users", string="Approved By", readonly=True, copy=False)
    approved_date = fields.Datetime(string="Approved On", readonly=True, copy=False)
    paid_by = fields.Many2one("res.users", string="Paid By", readonly=True, copy=False)
    paid_date = fields.Date(string="Payment Date", readonly=True, copy=False, tracking=True)
    payment_reference = fields.Char(string="Payment Reference", tracking=True, copy=False)
    rejected_by = fields.Many2one("res.users", string="Rejected By", readonly=True, copy=False)
    rejected_date = fields.Datetime(string="Rejected On", readonly=True, copy=False)
    reject_reason = fields.Text(string="Rejection Reason", readonly=True, copy=False)

    @api.onchange("po_id")
    def _onchange_po_id(self):
        if self.po_line_id and self.po_line_id.po_id != self.po_id:
            self.po_line_id = False

    @api.onchange("po_line_id")
    def _onchange_po_line_id(self):
        if self.po_line_id and not self.amount:
            self.amount = max(0.0, self.po_line_id.available_to_request)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name", _("New")) == _("New"):
                vals["name"] = self.env["ir.sequence"].next_by_code("construction.payment.request") or _("New")
        return super().create(vals_list)

    def _check_amounts(self):
        for req in self:
            if req.po_id.state not in ("approved", "partially_paid"):
                raise UserError(_("Purchase Order %s must be Approved before requesting payment.", req.po_id.name))
            if req.po_line_id.po_id != req.po_id:
                raise UserError(_("The selected item does not belong to Purchase Order %s.", req.po_id.name))
            if req.amount <= 0:
                raise UserError(_("Requested amount must be greater than zero."))
            other_reqs = req.po_line_id.payment_request_ids.filtered(
                lambda r: r != req and r.state not in ("rejected", "cancelled")
            )
            already_requested = sum(other_reqs.mapped("amount"))
            if already_requested + req.amount > req.po_line_id.amount + 0.01:
                available = max(0.0, req.po_line_id.amount - already_requested)
                raise UserError(_(
                    "Requested amount (%(amt)s) exceeds the remaining balance for item '%(item)s' (%(avail)s available).",
                    amt=req.amount, item=req.po_line_id.name, avail=available,
                ))

    def _notify_accounting(self):
        todo = self.env.ref("mail.mail_activity_data_todo", raise_if_not_found=False)
        group = self.env.ref("construction_budget_control.group_construction_accounting", raise_if_not_found=False)
        if not todo or not group:
            return
        users = (group.user_ids or getattr(group, "all_user_ids", self.env["res.users"])).filtered(
            lambda u: u.active and not u.share
        )
        for req in self:
            for user in users:
                req.activity_schedule(
                    activity_type_id=todo.id,
                    user_id=user.id,
                    summary=_("Payment approval needed"),
                    note=_("%(doc)s for %(po)s is waiting for Accounting approval.",
                           doc=req.name, po=req.po_id.name),
                )

    def action_submit(self):
        for req in self:
            if req.state != "draft":
                raise UserError(_("Only draft payment requests can be submitted."))
            req._check_amounts()
            req.write({
                "state": "accounting",
                "rejected_by": False,
                "rejected_date": False,
                "reject_reason": False,
            })
            req.message_post(body=_("Submitted for Accounting approval by %s.", self.env.user.name))
            req._notify_accounting()
        return True

    def action_approve(self):
        if not self.env.user.has_group("construction_budget_control.group_construction_accounting"):
            raise AccessError(_("Only Accounting approvers can approve payment requests."))
        for req in self:
            if req.state != "accounting":
                raise UserError(_("Only requests pending Accounting can be approved."))
            req._check_amounts()
            req.activity_unlink(["mail.mail_activity_data_todo"])
            req.write({
                "state": "approved",
                "approved_by": self.env.uid,
                "approved_date": fields.Datetime.now(),
            })
            req.message_post(body=_("Payment request approved by Accounting (%s).", self.env.user.name))
        return True

    def action_mark_paid(self):
        if not self.env.user.has_group("construction_budget_control.group_construction_accounting"):
            raise AccessError(_("Only Accounting approvers can mark a payment request as paid."))
        for req in self:
            if req.state != "approved":
                raise UserError(_("Only approved payment requests can be marked as paid."))
            req.write({
                "state": "paid",
                "paid_by": self.env.uid,
                "paid_date": req.paid_date or fields.Date.context_today(req),
            })
            req.message_post(body=_("Marked as paid by %s.", self.env.user.name))
            req.po_id._update_payment_state()
        return True

    def action_open_reject_wizard(self):
        self.ensure_one()
        if self.state != "accounting":
            raise UserError(_("Only requests pending Accounting can be rejected."))
        if not self.env.user.has_group("construction_budget_control.group_construction_accounting"):
            raise AccessError(_("Only Accounting approvers can reject payment requests."))
        return {
            "type": "ir.actions.act_window",
            "name": _("Reject"),
            "res_model": "construction.reject.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_res_model": self._name, "default_res_id": self.id},
        }

    def _do_reject(self, reason):
        for req in self:
            if req.state != "accounting":
                raise UserError(_("Only requests pending Accounting can be rejected."))
            req.activity_unlink(["mail.mail_activity_data_todo"])
            req.write({
                "state": "rejected",
                "rejected_by": self.env.uid,
                "rejected_date": fields.Datetime.now(),
                "reject_reason": reason,
            })
            req.message_post(body=_("Rejected by Accounting (%(user)s). Reason: %(reason)s",
                                    user=self.env.user.name, reason=reason))

    def action_reset_to_draft(self):
        for req in self:
            if req.state not in ("rejected", "cancelled"):
                raise UserError(_("Only rejected or cancelled requests can be reset to draft."))
            req.write({"state": "draft"})
        return True

    def action_cancel(self):
        for req in self:
            if req.state == "paid":
                raise UserError(_("A paid payment request cannot be cancelled."))
            req.activity_unlink(["mail.mail_activity_data_todo"])
            req.write({"state": "cancelled"})
        return True

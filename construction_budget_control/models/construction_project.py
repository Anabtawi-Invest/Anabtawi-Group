import base64
import io

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .construction_approval_mixin import APPROVAL_STATES


class ConstructionProject(models.Model):
    _name = "construction.project"
    _description = "Construction Project"
    _inherit = ["construction.approval.mixin"]
    _order = "id desc"

    name = fields.Char(string="Project Name", required=True, tracking=True)
    code = fields.Char(string="Reference", readonly=True, copy=False, default=lambda self: _("New"))
    state = fields.Selection(
        selection_add=[("closed", "Closed")],
        ondelete={"closed": "set default"},
    )
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    project_company_id = fields.Many2one("construction.company", string="Project Company", tracking=True, index=True)
    currency_id = fields.Many2one(
        "res.currency",
        string="Currency",
        required=True,
        tracking=True,
        default=lambda self: self.env.company.currency_id,
    )
    client_name = fields.Char(string="Client")
    location = fields.Char()
    project_manager_id = fields.Many2one("res.users", string="Project Manager", tracking=True,
                                         default=lambda self: self.env.user)
    start_date = fields.Date()
    end_date = fields.Date()
    description = fields.Html()

    budget_line_ids = fields.One2many("construction.budget.line", "project_id", string="Budget Lines", copy=True)
    total_budget = fields.Monetary(string="Total Budget", compute="_compute_total_budget", store=True, tracking=True)
    committed_amount = fields.Monetary(string="Committed", compute="_compute_usage")
    paid_amount = fields.Monetary(string="Paid", compute="_compute_usage")
    remaining_committed = fields.Monetary(string="Remaining Committed", compute="_compute_usage")
    pending_amount = fields.Monetary(string="Pending", compute="_compute_usage")
    remaining_amount = fields.Monetary(string="Remaining Budget", compute="_compute_usage")
    used_pct = fields.Float(string="% Used", compute="_compute_usage")

    rfq_ids = fields.One2many("construction.rfq", "project_id", string="RFQs")
    po_ids = fields.One2many("construction.po", "project_id", string="Purchase Orders")
    rfq_count = fields.Integer(compute="_compute_counts")
    po_count = fields.Integer(compute="_compute_counts")

    @api.depends("budget_line_ids.planned_amount")
    def _compute_total_budget(self):
        for project in self:
            project.total_budget = sum(project.budget_line_ids.mapped("planned_amount"))

    @api.depends("budget_line_ids.committed_amount", "budget_line_ids.pending_amount", "total_budget",
                 "po_ids.paid_amount", "po_ids.state")
    def _compute_usage(self):
        for project in self:
            lines = project.budget_line_ids
            committed = sum(lines.mapped("committed_amount"))
            paid = sum(
                project.po_ids.filtered(lambda p: p.state not in ("draft", "rejected", "cancelled")).mapped("paid_amount")
            )
            project.committed_amount = committed
            project.paid_amount = paid
            project.remaining_committed = max(0.0, committed - paid)
            project.pending_amount = sum(lines.mapped("pending_amount"))
            project.remaining_amount = project.total_budget - paid
            used = committed + project.pending_amount
            project.used_pct = used / project.total_budget * 100 if project.total_budget else 0.0

    @api.depends("rfq_ids", "po_ids")
    def _compute_counts(self):
        for project in self:
            project.rfq_count = len(project.rfq_ids)
            project.po_count = len(project.po_ids)

    @api.onchange("project_company_id")
    def _onchange_project_company_id(self):
        if self.project_company_id and self.project_company_id.currency_id:
            self.currency_id = self.project_company_id.currency_id

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("code", _("New")) == _("New"):
                vals["code"] = self.env["ir.sequence"].next_by_code("construction.project") or _("New")
        return super().create(vals_list)

    @api.depends("name", "code")
    def _compute_display_name(self):
        for project in self:
            if project.code and project.code != _("New"):
                project.display_name = "[%s] %s" % (project.code, project.name or "")
            else:
                project.display_name = project.name or ""

    def write(self, vals):
        if "budget_line_ids" in vals:
            locked = self.filtered(lambda p: p.state not in ("draft", "rejected"))
            if locked:
                raise UserError(_("Budget lines can only be changed while the project is in Draft. "
                                  "Use 'Revise Budget' to reopen it."))
        return super().write(vals)

    # ------------------------------------------------------------------
    # Approval hooks
    # ------------------------------------------------------------------
    def _get_approval_amount(self):
        return self.total_budget

    def _get_submit_states(self):
        return ("draft",)

    def _check_before_submit(self):
        if not self.budget_line_ids:
            raise UserError(_("Add at least one budget line before submitting."))
        if self.total_budget <= 0:
            raise UserError(_("The total budget must be greater than zero."))
        for line in self.budget_line_ids:
            committed, pending = line._get_usage()
            if line.planned_amount < committed + pending:
                raise UserError(_(
                    "Budget for '%(cat)s' (%(planned)s) is lower than what is already committed/pending "
                    "(%(used)s).", cat=line.category_id.name, planned=line.planned_amount,
                    used=committed + pending,
                ))

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def action_revise_budget(self):
        """Reopen an approved budget for changes. It must be approved again."""
        if not self.env.user.has_group("construction_budget_control.group_construction_manager"):
            raise UserError(_("Only Construction Administrators can revise an approved budget."))
        for project in self:
            if project.state != "approved":
                raise UserError(_("Only approved budgets can be revised."))
            project._write_state({"state": "draft"})
            project.message_post(body=_("Budget reopened for revision by %s. "
                                        "New RFQs are blocked until it is approved again.", self.env.user.name))
        return True

    def action_close(self):
        for project in self:
            if project.state != "approved":
                raise UserError(_("Only approved projects can be closed."))
            open_pos = project.po_ids.filtered(lambda p: p.state not in ("closed", "cancelled"))
            if open_pos:
                raise UserError(_(
                    "All Purchase Orders must be closed or cancelled before closing the project (open: %s).",
                    ", ".join(open_pos.mapped("name")),
                ))
            pending_rfqs = project.rfq_ids.filtered(lambda r: r.state not in ("approved", "rejected", "cancelled"))
            if pending_rfqs:
                raise UserError(_(
                    "Finish or cancel all pending RFQs before closing the project (%s).",
                    ", ".join(pending_rfqs.mapped("name")),
                ))
            project._write_state({"state": "closed"})
            project.message_post(body=_("Project closed by %s.", self.env.user.name))
        return True

    def action_reopen(self):
        for project in self:
            if project.state != "closed":
                raise UserError(_("Only closed projects can be reopened."))
            project._write_state({"state": "approved"})
            project.message_post(body=_("Project reopened by %s.", self.env.user.name))
        return True

    def action_view_rfqs(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("RFQs"),
            "res_model": "construction.rfq",
            "view_mode": "list,form",
            "domain": [("project_id", "=", self.id)],
            "context": {"default_project_id": self.id},
        }

    def action_view_pos(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Purchase Orders"),
            "res_model": "construction.po",
            "view_mode": "list,form",
            "domain": [("project_id", "=", self.id)],
            "context": {"create": False},
        }

    def action_export_budget_xlsx(self):
        self.ensure_one()
        try:
            import xlsxwriter
        except ImportError as e:
            raise UserError(_("The Python library 'xlsxwriter' is required for Excel export.")) from e

        state_labels = dict(APPROVAL_STATES + [
            ("partially_paid", "Partially Paid"), ("received", "Received"),
            ("paid", "Paid"), ("closed", "Closed"),
        ])
        output = io.BytesIO()
        wb = xlsxwriter.Workbook(output, {"in_memory": True})
        title = wb.add_format({"bold": True, "font_size": 14})
        bold = wb.add_format({"bold": True})
        head = wb.add_format({"bold": True, "bg_color": "#D9E1F2", "border": 1})
        money = wb.add_format({"num_format": "#,##0.00", "border": 1})
        money_bold = wb.add_format({"num_format": "#,##0.00", "border": 1, "bold": True})
        cell = wb.add_format({"border": 1})
        pct = wb.add_format({"num_format": "0.0\"%\"", "border": 1})

        ws = wb.add_worksheet("Budget")
        ws.set_column(0, 0, 28)
        ws.set_column(1, 7, 18)
        ws.write(0, 0, self.display_name, title)
        ws.write(1, 0, _("Client: %s", self.client_name or "-"))
        ws.write(2, 0, _("Status: %s", state_labels.get(self.state, self.state)))
        ws.write(3, 0, _("Currency: %s", self.currency_id.name or ""))

        headers = [
            _("Category"), _("Budget"), _("Committed"), _("Paid"),
            _("Remaining Committed"), _("Pending"), _("Remaining Budget"), _("% Used"),
        ]
        for col, h in enumerate(headers):
            ws.write(5, col, h, head)
        row = 6
        for line in self.budget_line_ids:
            ws.write(row, 0, line.category_id.name, cell)
            ws.write_number(row, 1, line.planned_amount, money)
            ws.write_number(row, 2, line.committed_amount, money)
            ws.write_number(row, 3, line.paid_amount, money)
            ws.write_number(row, 4, line.remaining_committed, money)
            ws.write_number(row, 5, line.pending_amount, money)
            ws.write_number(row, 6, line.remaining_amount, money)
            ws.write_number(row, 7, line.used_pct, pct)
            row += 1
        ws.write(row, 0, _("Total"), head)
        ws.write_number(row, 1, self.total_budget, money_bold)
        ws.write_number(row, 2, self.committed_amount, money_bold)
        ws.write_number(row, 3, self.paid_amount, money_bold)
        ws.write_number(row, 4, self.remaining_committed, money_bold)
        ws.write_number(row, 5, self.pending_amount, money_bold)
        ws.write_number(row, 6, self.remaining_amount, money_bold)
        ws.write_number(row, 7, self.used_pct, pct)

        ws2 = wb.add_worksheet("Purchase Orders")
        ws2.set_column(0, 8, 18)
        po_headers = [_("PO"), _("Category"), _("Vendor"), _("RFQ"), _("Amount"), _("Paid"), _("Remaining"), _("Invoices"), _("Status"), _("Date")]
        for col, h in enumerate(po_headers):
            ws2.write(0, col, h, head)
        r = 1
        for po in self.po_ids.sorted("id"):
            ws2.write(r, 0, po.name, cell)
            ws2.write(r, 1, po.budget_line_id.category_id.name or "", cell)
            ws2.write(r, 2, po.vendor_id.name or "", cell)
            ws2.write(r, 3, po.rfq_id.name or "", cell)
            ws2.write_number(r, 4, po.amount, money)
            ws2.write_number(r, 5, po.paid_amount, money)
            ws2.write_number(r, 6, po.remaining_to_pay, money)
            ws2.write_number(r, 7, po.invoice_count, cell)
            ws2.write(r, 8, state_labels.get(po.state, po.state), cell)
            ws2.write(r, 9, fields.Date.to_string(po.date) if po.date else "", cell)
            r += 1
        live_pos = self.po_ids.filtered(lambda p: p.state != "cancelled")
        ws2.write(r + 1, 3, _("Total"), bold)
        ws2.write_number(r + 1, 4, sum(live_pos.mapped("amount")), money_bold)
        ws2.write_number(r + 1, 5, sum(live_pos.mapped("paid_amount")), money_bold)
        ws2.write_number(r + 1, 6, sum(live_pos.mapped("remaining_to_pay")), money_bold)

        ws3 = wb.add_worksheet("Payment Requests")
        ws3.set_column(0, 7, 18)
        pay_headers = [_("Request"), _("PO"), _("Item"), _("Vendor"), _("Amount"), _("Status"), _("Paid Date"), _("Reference")]
        for col, h in enumerate(pay_headers):
            ws3.write(0, col, h, head)
        pr = 1
        pay_reqs = self.env["construction.payment.request"].search([("project_id", "=", self.id)], order="id asc")
        for req in pay_reqs:
            ws3.write(pr, 0, req.name, cell)
            ws3.write(pr, 1, req.po_id.name or "", cell)
            ws3.write(pr, 2, req.po_line_id.name or "", cell)
            ws3.write(pr, 3, req.vendor_id.name or "", cell)
            ws3.write_number(pr, 4, req.amount, money)
            ws3.write(pr, 5, state_labels.get(req.state, req.state), cell)
            ws3.write(pr, 6, fields.Date.to_string(req.paid_date) if req.paid_date else "", cell)
            ws3.write(pr, 7, req.payment_reference or "", cell)
            pr += 1
        wb.close()

        filename = "%s_budget.xlsx" % (self.code or self.name).replace("/", "-")
        attachment = self.env["ir.attachment"].create({
            "name": filename,
            "type": "binary",
            "datas": base64.b64encode(output.getvalue()),
            "res_model": self._name,
            "res_id": self.id,
            "mimetype": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        })
        return {
            "type": "ir.actions.act_url",
            "url": "/web/content/%s?download=true" % attachment.id,
            "target": "self",
        }

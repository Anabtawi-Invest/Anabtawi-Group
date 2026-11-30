from odoo import api, fields, models

from .construction_approval_mixin import PENDING_STATES

COMMITTED_PO_STATES = ("approved", "partially_paid", "received", "paid", "closed")


class ConstructionBudgetLine(models.Model):
    _name = "construction.budget.line"
    _description = "Construction Project Budget Line"
    _order = "project_id, sequence, id"

    sequence = fields.Integer(default=10)
    project_id = fields.Many2one("construction.project", required=True, ondelete="cascade", index=True)
    project_state = fields.Selection(related="project_id.state")
    category_id = fields.Many2one("construction.budget.category", string="Category", required=True, ondelete="restrict")
    name = fields.Char(string="Notes")
    company_id = fields.Many2one(related="project_id.company_id", store=True)
    currency_id = fields.Many2one(related="project_id.currency_id")

    planned_amount = fields.Monetary(string="Budget", required=True)
    committed_amount = fields.Monetary(string="Committed", compute="_compute_amounts",
                                       help="Approved, partially paid, paid and closed POs.")
    paid_amount = fields.Monetary(string="Paid", compute="_compute_amounts",
                                  help="Total amount paid across POs for this category.")
    remaining_committed = fields.Monetary(string="Remaining Committed", compute="_compute_amounts",
                                          help="Committed PO amount still unpaid (Committed - Paid).")
    pending_amount = fields.Monetary(string="Pending", compute="_compute_amounts",
                                     help="Offer selections and POs waiting for approval, "
                                          "and approved offers whose PO is not approved yet.")
    remaining_amount = fields.Monetary(string="Remaining Budget", compute="_compute_amounts",
                                       help="Total budget minus paid amount (Budget - Paid).")
    used_pct = fields.Float(string="% Used", compute="_compute_amounts")

    rfq_ids = fields.One2many("construction.rfq", "budget_line_id", string="RFQs")
    po_ids = fields.One2many("construction.po", "budget_line_id", string="POs")

    _project_category_uniq = models.Constraint(
        "UNIQUE(project_id, category_id)", "Each category can appear only once per project."
    )
    _planned_positive = models.Constraint(
        "CHECK(planned_amount >= 0)", "Budget amounts cannot be negative."
    )

    @api.depends("planned_amount", "rfq_ids.state", "rfq_ids.selected_amount",
                 "po_ids.state", "po_ids.amount", "po_ids.paid_amount")
    def _compute_amounts(self):
        for line in self:
            committed, pending = line._get_usage()
            paid = sum(line.po_ids.filtered(lambda p: p.state in COMMITTED_PO_STATES).mapped("paid_amount"))
            line.committed_amount = committed
            line.paid_amount = paid
            line.remaining_committed = max(0.0, committed - paid)
            line.pending_amount = pending
            line.remaining_amount = line.planned_amount - paid
            line.used_pct = (committed + pending) / line.planned_amount * 100 if line.planned_amount else 0.0

    def _get_usage(self, exclude_rfq=None, exclude_po=None):
        """Return (committed, pending) for this line, optionally ignoring one RFQ/PO."""
        self.ensure_one()
        committed = pending = 0.0
        pos = self.po_ids.filtered(lambda p: p != exclude_po)
        for po in pos:
            if po.state in COMMITTED_PO_STATES:
                committed += po.amount
            elif po.state in PENDING_STATES:
                pending += po.amount
        for rfq in self.rfq_ids.filtered(lambda r: r != exclude_rfq):
            if rfq.state in PENDING_STATES:
                pending += rfq.selected_amount
            elif rfq.state == "approved":
                # approved offer reserves budget until its PO is in approval or approved
                active_po = rfq.po_ids.filtered(
                    lambda p: p != exclude_po and p.state not in ("draft", "rejected", "cancelled")
                )
                live_po = rfq.po_ids.filtered(lambda p: p != exclude_po and p.state != "cancelled")
                if live_po and not active_po:
                    pending += rfq.selected_amount
        return committed, pending

    def get_available(self, exclude_rfq=None, exclude_po=None):
        self.ensure_one()
        committed, pending = self._get_usage(exclude_rfq=exclude_rfq, exclude_po=exclude_po)
        return self.planned_amount - committed - pending

    @api.depends("category_id", "project_id")
    def _compute_display_name(self):
        for line in self:
            line.display_name = "%s - %s" % (line.project_id.name or "", line.category_id.name or "")

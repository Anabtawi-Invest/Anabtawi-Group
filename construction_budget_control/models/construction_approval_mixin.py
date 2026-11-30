from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

MODULE = "construction_budget_control"

APPROVAL_STATES = [
    ("draft", "Draft"),
    ("accounting", "Pending Accounting"),
    ("gm", "Pending General Manager"),
    ("chairman", "Pending Chairman"),
    ("approved", "Approved"),
    ("rejected", "Rejected"),
    ("cancelled", "Cancelled"),
]

PENDING_STATES = ("accounting", "gm", "chairman")

# approval stage -> (group xml id, label, user field, date field)
STAGES = {
    "accounting": ("group_construction_accounting", "Accounting", "accounting_user_id", "accounting_date"),
    "gm": ("group_construction_gm", "General Manager", "gm_user_id", "gm_date"),
    "chairman": ("group_construction_chairman", "Chairman", "chairman_user_id", "chairman_date"),
}


class ConstructionApprovalMixin(models.AbstractModel):
    """Shared approval chain: Accounting -> GM (threshold) -> Chairman (threshold).

    Models using it must define ``company_id`` and ``currency_id`` and
    implement ``_get_approval_amount()``. Optional hooks:
    ``_check_before_submit()``, ``_on_approved()``, ``_get_submit_states()``,
    ``_get_reset_state()``.
    """

    _name = "construction.approval.mixin"
    _description = "Construction Approval Mixin"
    _inherit = ["mail.thread", "mail.activity.mixin"]

    state = fields.Selection(
        APPROVAL_STATES, string="Status", default="draft", required=True,
        readonly=True, tracking=True, copy=False, index=True,
    )
    gm_required = fields.Boolean(string="Needs GM Approval", readonly=True, copy=False)
    chairman_required = fields.Boolean(string="Needs Chairman Approval", readonly=True, copy=False)

    submitted_by = fields.Many2one("res.users", string="Submitted By", readonly=True, copy=False)
    submitted_date = fields.Datetime(string="Submitted On", readonly=True, copy=False)
    accounting_user_id = fields.Many2one("res.users", string="Accounting Approval", readonly=True, copy=False)
    accounting_date = fields.Datetime(string="Accounting Approved On", readonly=True, copy=False)
    gm_user_id = fields.Many2one("res.users", string="GM Approval", readonly=True, copy=False)
    gm_date = fields.Datetime(string="GM Approved On", readonly=True, copy=False)
    chairman_user_id = fields.Many2one("res.users", string="Chairman Approval", readonly=True, copy=False)
    chairman_date = fields.Datetime(string="Chairman Approved On", readonly=True, copy=False)
    rejected_by = fields.Many2one("res.users", string="Rejected By", readonly=True, copy=False)
    rejected_date = fields.Datetime(string="Rejected On", readonly=True, copy=False)
    reject_reason = fields.Text(string="Rejection Reason", readonly=True, copy=False)

    can_approve = fields.Boolean(compute="_compute_can_approve")

    # ------------------------------------------------------------------
    # Hooks
    # ------------------------------------------------------------------
    def _get_approval_amount(self):
        raise NotImplementedError

    def _check_before_submit(self):
        """Raise UserError when the record cannot be submitted."""

    def _on_approved(self):
        """Called once the final approval is given."""

    def _get_submit_states(self):
        return ("draft",)

    def _get_reset_state(self):
        return "draft"

    def _uses_multi_stage_thresholds(self):
        return True

    def _get_protected_fields(self):
        """Fields that may only change through the workflow buttons."""
        return {
            "state", "gm_required", "chairman_required", "submitted_by", "submitted_date",
            "accounting_user_id", "accounting_date", "gm_user_id", "gm_date",
            "chairman_user_id", "chairman_date", "rejected_by", "rejected_date", "reject_reason",
        }

    # ------------------------------------------------------------------
    # Write guard
    # ------------------------------------------------------------------
    def _write_state(self, vals):
        return self.with_context(construction_workflow_write=True).write(vals)

    def write(self, vals):
        if (
            not self.env.su
            and not self.env.context.get("construction_workflow_write")
            and self._get_protected_fields() & set(vals)
        ):
            raise AccessError(_("Status and approval fields can only be changed using the workflow buttons."))
        return super().write(vals)

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su and not self.env.context.get("construction_workflow_write"):
            protected = self._get_protected_fields() - {"state"}
            for vals in vals_list:
                if (protected & set(vals)) or (vals.get("state") and vals["state"] != "draft"):
                    raise AccessError(_("Status and approval fields cannot be set on creation."))
        return super().create(vals_list)

    # ------------------------------------------------------------------
    @api.depends("state")
    @api.depends_context("uid")
    def _compute_can_approve(self):
        user = self.env.user
        for rec in self:
            stage = STAGES.get(rec.state)
            rec.can_approve = bool(stage) and user.has_group("%s.%s" % (MODULE, stage[0]))

    def _check_stage_group(self, stage):
        group_xmlid, label = STAGES[stage][0], STAGES[stage][1]
        if not self.env.user.has_group("%s.%s" % (MODULE, group_xmlid)):
            raise AccessError(_("Only %s approvers can approve at this stage.", label))

    def _notify_stage(self):
        """Create a To-Do activity for every user of the current stage's group."""
        todo = self.env.ref("mail.mail_activity_data_todo", raise_if_not_found=False)
        for rec in self:
            stage = STAGES.get(rec.state)
            if not stage or not todo:
                continue
            group = self.env.ref("%s.%s" % (MODULE, stage[0]), raise_if_not_found=False)
            if not group:
                continue
            users = group.user_ids or getattr(group, "all_user_ids", self.env["res.users"])
            users = users.filtered(lambda u: u.active and not u.share)
            for user in users:
                rec.activity_schedule(
                    activity_type_id=todo.id,
                    user_id=user.id,
                    summary=_("%s approval needed", stage[1]),
                    note=_("%(doc)s is waiting for your approval.", doc=rec.display_name),
                )

    def _clear_approval_activities(self):
        self.activity_unlink(["mail.mail_activity_data_todo"])

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def action_submit(self):
        for rec in self:
            if rec.state not in rec._get_submit_states():
                raise UserError(_("%s cannot be submitted in its current status.", rec.display_name))
            rec._check_before_submit()
            if rec._uses_multi_stage_thresholds():
                amount = rec._get_approval_amount()
                company = rec.company_id or self.env.company
                rec_currency = rec.currency_id or company.currency_id
                if rec_currency and company.currency_id and rec_currency != company.currency_id:
                    amount_company = rec_currency._convert(
                        amount, company.currency_id, company, fields.Date.context_today(rec)
                    )
                else:
                    amount_company = amount
                chairman_required = amount_company >= company.construction_chairman_threshold
                gm_required = chairman_required or amount_company >= company.construction_gm_threshold
            else:
                chairman_required = False
                gm_required = False
            rec._clear_approval_activities()
            rec._write_state({
                "state": "accounting",
                "gm_required": gm_required,
                "chairman_required": chairman_required,
                "submitted_by": self.env.uid,
                "submitted_date": fields.Datetime.now(),
                "accounting_user_id": False, "accounting_date": False,
                "gm_user_id": False, "gm_date": False,
                "chairman_user_id": False, "chairman_date": False,
                "rejected_by": False, "rejected_date": False, "reject_reason": False,
            })
            rec.message_post(body=_("Submitted for approval by %s.", self.env.user.name))
            rec._notify_stage()
        return True

    def action_approve(self):
        for rec in self:
            stage = rec.state
            if stage not in STAGES:
                raise UserError(_("%s is not waiting for approval.", rec.display_name))
            rec._check_stage_group(stage)
            __, label, user_field, date_field = STAGES[stage]
            if stage == "accounting":
                next_state = "gm" if rec.gm_required else "approved"
            elif stage == "gm":
                next_state = "chairman" if rec.chairman_required else "approved"
            else:
                next_state = "approved"
            rec._clear_approval_activities()
            rec._write_state({user_field: self.env.uid, date_field: fields.Datetime.now(), "state": next_state})
            if next_state == "approved":
                rec.message_post(body=_("Approved by %(label)s (%(user)s). Final approval.",
                                        label=label, user=self.env.user.name))
                rec._on_approved()
            else:
                rec.message_post(body=_("Approved by %(label)s (%(user)s). Forwarded to %(next)s.",
                                        label=label, user=self.env.user.name, next=STAGES[next_state][1]))
                rec._notify_stage()
        return True

    def action_open_reject_wizard(self):
        self.ensure_one()
        if self.state not in STAGES:
            raise UserError(_("Only records waiting for approval can be rejected."))
        self._check_stage_group(self.state)
        return {
            "type": "ir.actions.act_window",
            "name": _("Reject"),
            "res_model": "construction.reject.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_res_model": self._name, "default_res_id": self.id},
        }

    def _do_reject(self, reason):
        for rec in self:
            if rec.state not in STAGES:
                raise UserError(_("%s is not waiting for approval.", rec.display_name))
            rec._check_stage_group(rec.state)
            label = STAGES[rec.state][1]
            rec._clear_approval_activities()
            rec._write_state({
                "state": "rejected",
                "rejected_by": self.env.uid,
                "rejected_date": fields.Datetime.now(),
                "reject_reason": reason,
            })
            rec.message_post(body=_("Rejected by %(label)s (%(user)s). Reason: %(reason)s",
                                    label=label, user=self.env.user.name, reason=reason))
            if rec.submitted_by:
                rec.activity_schedule(
                    "mail.mail_activity_data_todo",
                    user_id=rec.submitted_by.id,
                    summary=_("Rejected: %s", rec.display_name),
                    note=reason,
                )

    def action_reset_to_draft(self):
        for rec in self:
            if rec.state not in ("rejected", "cancelled"):
                raise UserError(_("Only rejected or cancelled records can be reset."))
            rec._write_state({"state": rec._get_reset_state()})
            rec.message_post(body=_("Reset by %s.", self.env.user.name))
        return True

    def action_cancel(self):
        for rec in self:
            if rec.state == "cancelled":
                continue
            rec._clear_approval_activities()
            rec._write_state({"state": "cancelled"})
            rec.message_post(body=_("Cancelled by %s.", self.env.user.name))
        return True

    def unlink(self):
        if any(rec.state != "draft" for rec in self) and not self.env.user.has_group(
            "%s.group_construction_manager" % MODULE
        ):
            raise UserError(_("Only draft records can be deleted. Cancel it instead."))
        return super().unlink()

# -*- coding: utf-8 -*-
from calendar import month_name
from datetime import date

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError


MONTH_SELECTION = [
    ("1", "January"),
    ("2", "February"),
    ("3", "March"),
    ("4", "April"),
    ("5", "May"),
    ("6", "June"),
    ("7", "July"),
    ("8", "August"),
    ("9", "September"),
    ("10", "October"),
    ("11", "November"),
    ("12", "December"),
]


class HrSalaryAttachment(models.Model):
    _inherit = "hr.salary.attachment"

    state = fields.Selection(
        selection_add=[("paused", "Paused")],
        ondelete={"paused": "set default"},
    )

    pause_start_month = fields.Selection(
        MONTH_SELECTION,
        string="Pause From Month",
        copy=False,
        help="First month to skip (inclusive).",
    )
    pause_start_year = fields.Integer(
        string="Pause From Year",
        copy=False,
    )
    pause_start = fields.Date(
        string="Pause Start",
        compute="_compute_pause_window",
        store=True,
        copy=False,
        help="Technical first day of the pause-from month.",
    )
    resume_month = fields.Selection(
        MONTH_SELECTION,
        string="Resume Month",
        copy=False,
        help="First payroll month that should deduct this adjustment again.",
    )
    resume_year = fields.Integer(
        string="Resume Year",
        copy=False,
        help="Year of the resume month.",
    )
    resume_from = fields.Date(
        string="Resume From",
        compute="_compute_pause_window",
        store=True,
        copy=False,
        help="Technical first day of the resume month.",
    )
    pause_reason = fields.Char(string="Pause Reason", copy=False)
    is_paused = fields.Boolean(
        string="Paused",
        compute="_compute_is_paused",
        search="_search_is_paused",
    )
    pause_label = fields.Char(string="Pause Status", compute="_compute_is_paused")

    @api.depends(
        "pause_start_month",
        "pause_start_year",
        "resume_month",
        "resume_year",
    )
    def _compute_pause_window(self):
        for attachment in self:
            if attachment.pause_start_month and attachment.pause_start_year:
                attachment.pause_start = date(
                    int(attachment.pause_start_year),
                    int(attachment.pause_start_month),
                    1,
                )
            else:
                attachment.pause_start = False
            if attachment.resume_month and attachment.resume_year:
                attachment.resume_from = date(
                    int(attachment.resume_year),
                    int(attachment.resume_month),
                    1,
                )
            else:
                attachment.resume_from = False

    @api.depends(
        "state",
        "pause_start",
        "resume_from",
        "pause_start_month",
        "pause_start_year",
        "resume_month",
        "resume_year",
    )
    def _compute_is_paused(self):
        for attachment in self:
            paused = attachment.state == "paused"
            attachment.is_paused = paused
            start = attachment.pause_start
            resume = attachment.resume_from
            if paused and start and resume:
                attachment.pause_label = _("Pause %s %s → resume %s %s") % (
                    month_name[start.month],
                    start.year,
                    month_name[resume.month],
                    resume.year,
                )
            elif paused and resume:
                attachment.pause_label = _("Resume from %s %s") % (
                    month_name[resume.month],
                    resume.year,
                )
            elif paused:
                attachment.pause_label = _("Paused")
            else:
                attachment.pause_label = False

    def _search_is_paused(self, operator, value):
        if operator in ("=", "!=") and isinstance(value, bool):
            want_paused = value if operator == "=" else not value
            if want_paused:
                return [("state", "=", "paused")]
            return [("state", "!=", "paused")]
        raise UserError(_("Unsupported search on Paused."))

    def _anabtawi_running_state_key(self):
        """Native Running/open selection key (varies by Odoo version)."""
        selection = self._fields["state"]._description_selection(self.env)
        preferred = ("open", "running", "1_open")
        keys = {key for key, _label in selection}
        for key in preferred:
            if key in keys:
                return key
        for key, label in selection:
            if key != "paused" and "run" in (label or "").lower():
                return key
        return "open"

    def _anabtawi_is_running(self):
        """True when native status is Running/open (not paused/closed)."""
        self.ensure_one()
        state = getattr(self, "state", False)
        if not state:
            return True
        return str(state).lower() in ("open", "running", "1_open")

    def _anabtawi_is_paused_state(self):
        self.ensure_one()
        return self.state == "paused"

    def _anabtawi_is_paused_for_period(self, date_from, date_to=None):
        """Skip deduction only for payslip months inside the pause window.

        Window is: pause_start month .. month before resume (inclusive start, exclusive resume).
        Example: pause December 2026, resume January 2027 → only December is skipped.
        """
        self.ensure_one()
        if not self.resume_from or not date_from:
            return False
        if isinstance(date_from, str):
            date_from = fields.Date.to_date(date_from)
        slip_ym = (date_from.year, date_from.month)
        resume_ym = (self.resume_from.year, self.resume_from.month)
        if self.pause_start:
            start_ym = (self.pause_start.year, self.pause_start.month)
            return start_ym <= slip_ym < resume_ym
        # Legacy records with only resume_from: skip every month before resume.
        return slip_ym < resume_ym

    def _anabtawi_apply_pause(
        self,
        pause_start_month,
        pause_start_year,
        resume_month,
        resume_year,
        pause_reason=False,
    ):
        self.write(
            {
                "state": "paused",
                "pause_start_month": pause_start_month,
                "pause_start_year": pause_start_year,
                "resume_month": resume_month,
                "resume_year": resume_year,
                "pause_reason": pause_reason or False,
            }
        )

    def _anabtawi_do_resume(self, auto=False):
        running = self._anabtawi_running_state_key()
        for attachment in self:
            attachment.write(
                {
                    "state": running,
                    "pause_start_month": False,
                    "pause_start_year": False,
                    "resume_month": False,
                    "resume_year": False,
                    "pause_reason": False,
                }
            )
            if hasattr(attachment, "message_post"):
                if auto:
                    body = _("Salary adjustment automatically resumed (resume month reached).")
                else:
                    body = _("Salary adjustment resumed (pause cleared).")
                attachment.message_post(body=body)
        return True

    def _anabtawi_auto_resume_for_period(self, date_from):
        """Re-open paused adjustments when the payslip month reaches resume month."""
        if not date_from:
            return self.browse()
        if isinstance(date_from, str):
            date_from = fields.Date.to_date(date_from)
        due = self.filtered(
            lambda a: a.state == "paused"
            and a.resume_from
            and (date_from.year, date_from.month)
            >= (a.resume_from.year, a.resume_from.month)
        )
        if due:
            due._anabtawi_do_resume(auto=True)
        return due

    def _get_active_amount(self):
        """Native Odoo calls this on a recordset (possibly multiple attachments)."""
        date_from = self.env.context.get("anabtawi_payslip_date_from")
        date_to = self.env.context.get("anabtawi_payslip_date_to")
        payslip = self.env.context.get("payslip")
        if payslip and len(payslip) == 1 and getattr(payslip, "date_from", False):
            date_from = date_from or payslip.date_from
            date_to = date_to or payslip.date_to

        attachments = self
        if date_from:
            attachments = self.filtered(
                lambda a: not a._anabtawi_is_paused_for_period(date_from, date_to)
            )
        if not attachments:
            return 0.0
        try:
            return super(HrSalaryAttachment, attachments)._get_active_amount()
        except AttributeError:
            total = 0.0
            for attachment in attachments:
                amount = getattr(attachment, "monthly_amount", 0.0) or 0.0
                remaining = getattr(attachment, "remaining_amount", None)
                if remaining is not None and amount:
                    amount = min(amount, remaining)
                total += amount
            return total

    def _anabtawi_check_pause_group(self):
        if not self.env.user.has_group(
            "anabtawi_salary_adjustment_pause.group_salary_adjustment_pause"
        ):
            raise AccessError(
                _("Only users in the Salary Adjustment Pause group can pause or resume adjustments.")
            )

    def action_open_pause_wizard(self):
        self.ensure_one()
        self._anabtawi_check_pause_group()
        if self.state == "paused":
            raise UserError(_("This salary adjustment is already paused."))
        if not self._anabtawi_is_running():
            raise UserError(_("Only running salary adjustments can be paused."))
        return {
            "type": "ir.actions.act_window",
            "name": _("Pause Salary Adjustment"),
            "res_model": "salary.attachment.pause.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {
                "default_attachment_id": self.id,
            },
        }

    def action_resume_now(self):
        self._anabtawi_check_pause_group()
        paused = self.filtered(
            lambda a: a.state == "paused" or a.resume_from or a.pause_start
        )
        return paused._anabtawi_do_resume(auto=False)

    def action_clear_pause(self):
        return self.action_resume_now()

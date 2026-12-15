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
        compute="_compute_resume_from",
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

    @api.depends("resume_month", "resume_year")
    def _compute_resume_from(self):
        for attachment in self:
            if attachment.resume_month and attachment.resume_year:
                attachment.resume_from = date(
                    int(attachment.resume_year),
                    int(attachment.resume_month),
                    1,
                )
            else:
                attachment.resume_from = False

    @api.depends("resume_from", "resume_month", "resume_year")
    def _compute_is_paused(self):
        today = fields.Date.context_today(self)
        today_ym = (today.year, today.month)
        for attachment in self:
            resume = attachment.resume_from
            # Active pause config while resume month is current or future
            # (still skips earlier / backdated payslips).
            paused = bool(resume) and (resume.year, resume.month) >= today_ym
            attachment.is_paused = paused
            if resume and paused:
                attachment.pause_label = _("Resume from %s %s") % (
                    month_name[resume.month],
                    resume.year,
                )
            elif resume:
                attachment.pause_label = _("Resumed from %s %s") % (
                    month_name[resume.month],
                    resume.year,
                )
            else:
                attachment.pause_label = False

    def _search_is_paused(self, operator, value):
        today = fields.Date.context_today(self)
        first_of_month = today.replace(day=1)
        if operator in ("=", "!=") and isinstance(value, bool):
            want_paused = value if operator == "=" else not value
            if want_paused:
                return [("resume_from", ">=", first_of_month)]
            return ["|", ("resume_from", "=", False), ("resume_from", "<", first_of_month)]
        raise UserError(_("Unsupported search on Paused."))

    def _anabtawi_is_running(self):
        """True when native status is still Running/open."""
        self.ensure_one()
        state = getattr(self, "state", False)
        if not state:
            return True
        state = str(state).lower()
        return state in ("open", "running", "1_open")

    def _anabtawi_is_paused_for_period(self, date_from, date_to=None):
        """Skip deduction when the payslip month is before the resume month."""
        self.ensure_one()
        if not self.resume_from or not date_from:
            return False
        if isinstance(date_from, str):
            date_from = fields.Date.to_date(date_from)
        slip_ym = (date_from.year, date_from.month)
        resume_ym = (self.resume_from.year, self.resume_from.month)
        return slip_ym < resume_ym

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
        for attachment in self:
            if not attachment.resume_from:
                continue
            attachment.write(
                {
                    "resume_month": False,
                    "resume_year": False,
                    "pause_reason": False,
                }
            )
            if hasattr(attachment, "message_post"):
                attachment.message_post(
                    body=_("Salary adjustment resumed (pause cleared).")
                )
        return True

    def action_clear_pause(self):
        return self.action_resume_now()

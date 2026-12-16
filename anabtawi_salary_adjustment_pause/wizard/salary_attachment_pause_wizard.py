# -*- coding: utf-8 -*-
from calendar import month_name
from datetime import date

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

from ..models.hr_salary_attachment import MONTH_SELECTION


class SalaryAttachmentPauseWizard(models.TransientModel):
    _name = "salary.attachment.pause.wizard"
    _description = "Pause Salary Adjustment For a Period"

    attachment_id = fields.Many2one(
        "hr.salary.attachment",
        string="Salary Adjustment",
        required=True,
        ondelete="cascade",
    )
    # Not DB-required: leftover transient rows break NOT NULL on upgrade.
    # Validate in action_confirm_pause instead.
    pause_start_month = fields.Selection(
        MONTH_SELECTION,
        string="Pause From Month",
        help="First month to skip (inclusive). Example: December.",
    )
    pause_start_year = fields.Integer(string="Pause From Year")
    resume_month = fields.Selection(
        MONTH_SELECTION,
        string="Resume Month",
        help="First month that deducts again (exclusive of pause). "
             "Example: January after pausing December.",
    )
    resume_year = fields.Integer(string="Resume Year")
    pause_reason = fields.Char(string="Reason")

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        today = fields.Date.context_today(self)
        # Default: pause current month, resume next month.
        res.setdefault("pause_start_year", today.year)
        res.setdefault("pause_start_month", str(today.month))
        if today.month == 12:
            year, month = today.year + 1, 1
        else:
            year, month = today.year, today.month + 1
        res.setdefault("resume_year", year)
        res.setdefault("resume_month", str(month))
        attachment_id = self.env.context.get("default_attachment_id")
        if attachment_id:
            res.setdefault("attachment_id", attachment_id)
        return res

    def action_confirm_pause(self):
        self.ensure_one()
        if not self.env.user.has_group(
            "anabtawi_salary_adjustment_pause.group_salary_adjustment_pause"
        ):
            raise AccessError(
                _("Only users in the Salary Adjustment Pause group can pause adjustments.")
            )
        attachment = self.attachment_id
        if attachment.state == "paused":
            raise UserError(_("This salary adjustment is already paused."))
        if not attachment._anabtawi_is_running():
            raise UserError(_("Only running salary adjustments can be paused."))
        if not self.pause_start_month or not self.pause_start_year:
            raise UserError(_("Set Pause From month and year."))
        if not self.resume_month or not self.resume_year:
            raise UserError(_("Set Resume month and year."))

        pause_start = date(int(self.pause_start_year), int(self.pause_start_month), 1)
        resume_from = date(int(self.resume_year), int(self.resume_month), 1)
        if resume_from <= pause_start:
            raise UserError(
                _(
                    "Resume month must be after Pause From.\n\n"
                    "Example: to pause only December 2026, set:\n"
                    "• Pause From = December 2026\n"
                    "• Resume = January 2027"
                )
            )

        attachment._anabtawi_apply_pause(
            self.pause_start_month,
            self.pause_start_year,
            self.resume_month,
            self.resume_year,
            self.pause_reason,
        )
        label = _("Paused %s %s → resume %s %s") % (
            month_name[int(self.pause_start_month)],
            self.pause_start_year,
            month_name[int(self.resume_month)],
            self.resume_year,
        )
        if self.pause_reason:
            label = "%s — %s" % (label, self.pause_reason)
        if hasattr(attachment, "message_post"):
            attachment.message_post(body=label)
        return {"type": "ir.actions.act_window_close"}

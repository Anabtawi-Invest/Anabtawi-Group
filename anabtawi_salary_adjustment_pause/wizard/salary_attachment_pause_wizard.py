# -*- coding: utf-8 -*-
from calendar import month_name
from datetime import date

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

from ..models.hr_salary_attachment import MONTH_SELECTION


class SalaryAttachmentPauseWizard(models.TransientModel):
    _name = "salary.attachment.pause.wizard"
    _description = "Pause Salary Adjustment Until Month"

    attachment_id = fields.Many2one(
        "hr.salary.attachment",
        string="Salary Adjustment",
        required=True,
        ondelete="cascade",
    )
    resume_month = fields.Selection(
        MONTH_SELECTION,
        string="Resume Month",
        required=True,
        help="First month that should deduct this adjustment again.",
    )
    resume_year = fields.Integer(string="Resume Year", required=True)
    pause_reason = fields.Char(string="Reason")

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        today = fields.Date.context_today(self)
        # Default resume = next month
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
        if not attachment._anabtawi_is_running():
            raise UserError(_("Only running salary adjustments can be paused."))
        resume_from = date(int(self.resume_year), int(self.resume_month), 1)
        today = fields.Date.context_today(self)
        current_month_start = today.replace(day=1)
        if resume_from <= current_month_start:
            raise UserError(
                _("Resume month must be after the current month (%s %s).")
                % (month_name[today.month], today.year)
            )
        attachment.write(
            {
                "resume_month": self.resume_month,
                "resume_year": self.resume_year,
                "pause_reason": self.pause_reason or False,
            }
        )
        label = _("Paused until %s %s") % (
            month_name[int(self.resume_month)],
            self.resume_year,
        )
        if self.pause_reason:
            label = "%s — %s" % (label, self.pause_reason)
        if hasattr(attachment, "message_post"):
            attachment.message_post(body=label)
        return {"type": "ir.actions.act_window_close"}

# -*- coding: utf-8 -*-
from odoo import models
from odoo.fields import Command


class HrPayslip(models.Model):
    _inherit = "hr.payslip"

    def _anabtawi_payslip_pause_context(self):
        self.ensure_one()
        return self.with_context(
            anabtawi_payslip_date_from=self.date_from,
            anabtawi_payslip_date_to=self.date_to,
            payslip=self,
        )

    def _anabtawi_slip_is_editable(self):
        self.ensure_one()
        state = (self.state or "draft").lower()
        return state in ("draft", "verify", "1_draft", "2_verify", "")

    def _anabtawi_employee_attachments(self):
        self.ensure_one()
        Attachment = self.env["hr.salary.attachment"]
        if not self.employee_id:
            return Attachment
        fields_dict = Attachment._fields
        if "employee_ids" in fields_dict:
            domain = [("employee_ids", "in", self.employee_id.id)]
        elif "employee_id" in fields_dict:
            domain = [("employee_id", "=", self.employee_id.id)]
        else:
            return Attachment
        return Attachment.search(domain)

    def _anabtawi_auto_resume_due_attachments(self):
        """When computing a resume-month payslip, move Paused → Running first."""
        for slip in self:
            if not slip.date_from:
                continue
            slip._anabtawi_employee_attachments().filtered(
                lambda a: a.state == "paused"
            )._anabtawi_auto_resume_for_period(slip.date_from)

    def _anabtawi_paused_but_active_this_month(self):
        """Paused attachments that should still deduct on this payslip month."""
        self.ensure_one()
        if not self.date_from:
            return self.env["hr.salary.attachment"]
        return self._anabtawi_employee_attachments().filtered(
            lambda a: a.state == "paused"
            and not a._anabtawi_is_paused_for_period(self.date_from, self.date_to)
        )

    def _anabtawi_with_temp_running_for_active_paused(self):
        """
        Native payslip logic ignores state=paused. Temporarily set Running for
        paused attachments that are outside the pause window so Oct/Nov still
        deduct while December is skipped.
        """
        self.ensure_one()
        active_paused = self._anabtawi_paused_but_active_this_month()
        if not active_paused:
            return active_paused, None
        running_key = active_paused._anabtawi_running_state_key()
        active_paused.with_context(
            tracking_disable=True,
            mail_notrack=True,
            anabtawi_skip_pause_hook=True,
        ).write({"state": running_key})
        return active_paused, running_key

    def _anabtawi_restore_paused(self, attachments):
        if not attachments:
            return
        still = attachments.exists().filtered(
            lambda a: a.resume_from
            and self.date_from
            and (self.date_from.year, self.date_from.month)
            < (a.resume_from.year, a.resume_from.month)
        )
        if still:
            still.with_context(
                tracking_disable=True,
                mail_notrack=True,
                anabtawi_skip_pause_hook=True,
            ).write({"state": "paused"})

    def _anabtawi_get_paused_attachments(self):
        """Attachments that must be skipped for this payslip month."""
        self.ensure_one()
        if not self.date_from:
            return self.env["hr.salary.attachment"]
        return self._anabtawi_employee_attachments().filtered(
            lambda a: (
                a._anabtawi_is_running() or a._anabtawi_is_paused_state()
            )
            and a._anabtawi_is_paused_for_period(self.date_from, self.date_to)
        )

    def _anabtawi_raw_active_amount(self, attachment):
        """Amount Odoo would take, ignoring pause period filter."""
        try:
            amount = getattr(attachment, "monthly_amount", 0.0) or 0.0
            remaining = getattr(attachment, "remaining_amount", None)
            if remaining is not None:
                return min(amount, remaining) if amount else (remaining or 0.0)
            raw = attachment.with_context(
                anabtawi_payslip_date_from=False,
                anabtawi_payslip_date_to=False,
                payslip=False,
            )
            if attachment.state != "paused":
                return raw._get_active_amount() or 0.0
            return amount
        except Exception:
            return getattr(attachment, "monthly_amount", 0.0) or 0.0

    def _anabtawi_paused_amount_by_input_type(self):
        self.ensure_one()
        amount_by_type = {}
        for attachment in self._anabtawi_get_paused_attachments():
            input_type = False
            for fname in ("other_input_type_id", "input_type_id", "payslip_input_type_id"):
                if fname in attachment._fields and getattr(attachment, fname, False):
                    input_type = getattr(attachment, fname)
                    break
            if not input_type:
                continue
            amount_by_type[input_type] = (
                amount_by_type.get(input_type, 0.0)
                + self._anabtawi_raw_active_amount(attachment)
            )
        return amount_by_type

    def _anabtawi_strip_paused_inputs(self):
        """Remove paused-window adjustment inputs from draft payslips."""
        for slip in self:
            if not slip._anabtawi_slip_is_editable() or "input_line_ids" not in slip._fields:
                continue
            amount_by_type = slip._anabtawi_paused_amount_by_input_type()
            if not amount_by_type:
                continue
            commands = []
            for line in slip.input_line_ids:
                input_type = getattr(line, "input_type_id", False)
                if not input_type or input_type not in amount_by_type:
                    continue
                deduct = abs(amount_by_type.pop(input_type, 0.0) or 0.0)
                if not deduct or not line.id:
                    continue
                current = line.amount or 0.0
                if abs(current) < 0.0005 or abs(abs(current) - deduct) < 0.0005:
                    commands.append(Command.delete(line.id))
                    continue
                if abs(current) > deduct:
                    new_amount = current + deduct if current < 0 else current - deduct
                    if abs(new_amount) < 0.0005:
                        commands.append(Command.delete(line.id))
                    else:
                        commands.append(Command.update(line.id, {"amount": new_amount}))
                else:
                    commands.append(Command.delete(line.id))
            if commands:
                slip.with_context(anabtawi_skip_pause_hook=True).write(
                    {"input_line_ids": commands}
                )

    def _compute_input_line_ids(self):
        if self.env.context.get("anabtawi_skip_pause_hook"):
            return super()._compute_input_line_ids()
        self._anabtawi_auto_resume_due_attachments()
        for slip in self:
            temp_opened, _key = slip._anabtawi_with_temp_running_for_active_paused()
            try:
                super(
                    HrPayslip, slip._anabtawi_payslip_pause_context()
                )._compute_input_line_ids()
            finally:
                slip._anabtawi_restore_paused(temp_opened)

    def compute_sheet(self):
        self._anabtawi_auto_resume_due_attachments()
        restored = []
        for slip in self:
            temp_opened, _key = slip._anabtawi_with_temp_running_for_active_paused()
            if temp_opened:
                restored.append((slip, temp_opened))
        try:
            res = super().compute_sheet()
        finally:
            for slip, temp_opened in restored:
                slip._anabtawi_restore_paused(temp_opened)
        self._anabtawi_strip_paused_inputs()
        return res

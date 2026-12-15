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
            attachments = slip._anabtawi_employee_attachments().filtered(
                lambda a: a.state == "paused"
            )
            attachments._anabtawi_auto_resume_for_period(slip.date_from)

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
        raw = attachment.with_context(
            anabtawi_payslip_date_from=False,
            anabtawi_payslip_date_to=False,
            payslip=False,
        )
        # Temporarily treat as running for amount calc if currently paused.
        try:
            if attachment.state == "paused":
                # Use monthly/remaining fields directly — native may ignore paused.
                amount = getattr(attachment, "monthly_amount", 0.0) or 0.0
                remaining = getattr(attachment, "remaining_amount", None)
                if remaining is not None:
                    return min(amount, remaining) if amount else (remaining or 0.0)
                return amount
            return raw._get_active_amount() or 0.0
        except Exception:
            amount = getattr(attachment, "monthly_amount", 0.0) or 0.0
            remaining = getattr(attachment, "remaining_amount", None)
            if remaining is not None:
                return min(amount, remaining) if amount else (remaining or 0.0)
            return amount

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
            amount_by_type[input_type] = amount_by_type.get(input_type, 0.0) + self._anabtawi_raw_active_amount(
                attachment
            )
        return amount_by_type

    def _anabtawi_strip_paused_inputs(self):
        """Remove paused adjustment inputs from draft payslips after compute_sheet."""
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
                if abs(current) < 0.0005:
                    commands.append(Command.delete(line.id))
                    continue
                if abs(abs(current) - deduct) < 0.0005:
                    commands.append(Command.delete(line.id))
                    continue
                if abs(current) > deduct:
                    if current < 0:
                        new_amount = current + deduct
                    else:
                        new_amount = current - deduct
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
            super(HrPayslip, slip._anabtawi_payslip_pause_context())._compute_input_line_ids()

    def compute_sheet(self):
        self._anabtawi_auto_resume_due_attachments()
        res = super().compute_sheet()
        self._anabtawi_strip_paused_inputs()
        return res

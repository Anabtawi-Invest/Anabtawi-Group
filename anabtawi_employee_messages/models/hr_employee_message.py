# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError


class HrEmployeeMessage(models.Model):
    _name = "hr.employee.message"
    _description = "Employee Message to HR"
    _order = "create_date desc, id desc"
    _inherit = ["mail.thread"]

    name = fields.Char(
        string="Subject",
        compute="_compute_name",
        store=True,
        readonly=False,
    )
    employee_id = fields.Many2one(
        "hr.employee",
        string="Employee",
        required=True,
        index=True,
        ondelete="cascade",
    )
    company_id = fields.Many2one(
        related="employee_id.company_id",
        store=True,
        readonly=True,
    )
    category_id = fields.Many2one(
        "hr.employee.message.category",
        string="Category",
        required=False,
        ondelete="set null",
    )
    body = fields.Text(string="Message", required=True)
    # Computed from ir.attachment (res_model/res_id) — no extra relation table.
    attachment_ids = fields.Many2many(
        "ir.attachment",
        string="Attachments",
        compute="_compute_attachment_ids",
        inverse="_inverse_attachment_ids",
    )
    hr_responsible_id = fields.Many2one(
        "res.users",
        string="HR Responsible",
        required=True,
        index=True,
        readonly=True,
        compute="_compute_hr_responsible_id",
        store=True,
        precompute=True,
    )
    state = fields.Selection(
        [
            ("new", "New"),
            ("read", "Read"),
        ],
        string="Status",
        default="new",
        required=True,
        tracking=True,
        index=True,
    )

    @api.depends("employee_id", "category_id", "body")
    def _compute_name(self):
        for message in self:
            employee = message.employee_id.name or _("Employee")
            if message.category_id:
                message.name = f"{message.category_id.name} — {employee}"
            else:
                message.name = _("Message — %s") % employee

    def _compute_attachment_ids(self):
        Attachment = self.env["ir.attachment"]
        for message in self:
            if not message.id:
                message.attachment_ids = Attachment
                continue
            message.attachment_ids = Attachment.search([
                ("res_model", "=", "hr.employee.message"),
                ("res_id", "=", message.id),
            ])

    def _inverse_attachment_ids(self):
        Attachment = self.env["ir.attachment"].sudo()
        for message in self:
            if not message.id:
                continue
            kept = message.attachment_ids
            existing = Attachment.search([
                ("res_model", "=", "hr.employee.message"),
                ("res_id", "=", message.id),
            ])
            (existing - kept).unlink()
            for attachment in kept:
                if attachment.res_model != "hr.employee.message" or attachment.res_id != message.id:
                    attachment.write({
                        "res_model": "hr.employee.message",
                        "res_id": message.id,
                    })

    @api.depends("employee_id", "employee_id.hr_responsible_id")
    def _compute_hr_responsible_id(self):
        for message in self:
            message.hr_responsible_id = message.employee_id.hr_responsible_id

    @api.model_create_multi
    def create(self, vals_list):
        Employee = self.env["hr.employee"].sudo()
        for vals in vals_list:
            employee = Employee.browse(vals.get("employee_id")).exists()
            if not employee:
                raise ValidationError(_("An employee is required."))
            if not employee.hr_responsible_id:
                raise UserError(
                    _(
                        "No HR Responsible is set on %(employee)s. "
                        "Ask HR to set HR Responsible on the employee profile."
                    )
                    % {"employee": employee.name}
                )
            if not (vals.get("body") or "").strip():
                raise ValidationError(_("Please write a message."))
            vals["body"] = vals["body"].strip()
            vals.setdefault("state", "new")
        return super().create(vals_list)

    def action_mark_read(self):
        self.write({"state": "read"})
        return True

    def action_mark_new(self):
        self.write({"state": "new"})
        return True

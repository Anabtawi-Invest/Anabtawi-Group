# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.fields import Command


class ApprovalRequest(models.Model):
    _inherit = "approval.request"

    # Company Loan salary input type (hr.payslip.input.type code).
    DEFAULT_ADVANCE_INPUT_TYPE_CODE = "com_lon"

    advance_employee_id = fields.Many2one(
        "hr.employee",
        string="Employee",
        index=True,
        copy=False,
    )
    advance_reason = fields.Text(string="Loan Reason")
    advance_input_type_id = fields.Many2one(
        "hr.payslip.input.type",
        string="Salary Input Type",
        domain="[('available_in_attachments', '=', True)]",
    )
    advance_duration_type = fields.Selection(
        [
            ("one", "One Time"),
            ("limited", "Limited"),
            ("unlimited", "Unlimited"),
        ],
        string="Duration",
    )
    advance_monthly_amount = fields.Monetary(
        string="Monthly Amount",
        currency_field="company_currency_id",
    )
    advance_total_amount = fields.Monetary(
        string="Total Amount",
        currency_field="company_currency_id",
        help="Required when Duration is Limited.",
    )
    advance_date_start = fields.Date(string="Adjustment Start Date")
    advance_salary_attachment_id = fields.Many2one(
        "hr.salary.attachment",
        string="Salary Adjustment",
        readonly=True,
        copy=False,
    )
    company_currency_id = fields.Many2one(
        related="company_id.currency_id",
        string="Company Currency",
        readonly=True,
    )
    can_current_user_decide = fields.Boolean(
        string="Can Current User Decide",
        compute="_compute_can_current_user_decide",
    )

    @api.depends("request_status", "approver_ids.user_id", "approver_ids.status", "category_id")
    def _compute_can_current_user_decide(self):
        user = self.env.user
        for request in self:
            if not request._is_employee_advance() or request.request_status != "pending":
                request.can_current_user_decide = False
                continue
            request.can_current_user_decide = bool(
                request.approver_ids.filtered(
                    lambda a: a.user_id == user and a.status in ("new", "pending")
                )
            )

    @api.model
    def _default_advance_input_type_id(self):
        InputType = self.env["hr.payslip.input.type"].sudo()
        input_type = InputType.search(
            [
                ("code", "=", self.DEFAULT_ADVANCE_INPUT_TYPE_CODE),
                ("available_in_attachments", "=", True),
            ],
            limit=1,
        )
        if not input_type:
            input_type = InputType.search(
                [("code", "=", self.DEFAULT_ADVANCE_INPUT_TYPE_CODE)],
                limit=1,
            )
        if not input_type:
            # Fallback by name if code differs in some DBs.
            input_type = InputType.search(
                [("name", "ilike", "company loan")],
                limit=1,
            )
        return input_type

    def _vals_is_employee_advance(self, vals):
        if vals.get("advance_employee_id") or vals.get("advance_reason"):
            return True
        category_id = vals.get("category_id")
        if not category_id:
            return False
        category = self.env["approval.category"].browse(category_id)
        return category.approval_type == "employee_advance"

    def _prepare_company_loan_defaults(self, vals):
        """Prefill salary fields so backend Approve works without the app form."""
        default_type = self._default_advance_input_type_id()
        if default_type and not vals.get("advance_input_type_id"):
            vals["advance_input_type_id"] = default_type.id
        if not vals.get("advance_duration_type"):
            vals["advance_duration_type"] = "one"
        amount = vals.get("amount")
        if amount and not vals.get("advance_monthly_amount"):
            vals["advance_monthly_amount"] = amount
        if not vals.get("advance_date_start"):
            vals["advance_date_start"] = fields.Date.context_today(self)
        return vals

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if self._vals_is_employee_advance(vals):
                self._prepare_company_loan_defaults(vals)
        return super().create(vals_list)

    @api.onchange("category_id", "advance_employee_id", "amount")
    def _onchange_employee_advance_default_input_type(self):
        for request in self:
            if not request._is_employee_advance():
                continue
            if not request.advance_input_type_id:
                request.advance_input_type_id = request._default_advance_input_type_id()
            if not request.advance_duration_type:
                request.advance_duration_type = "one"
            if request.amount and not request.advance_monthly_amount:
                request.advance_monthly_amount = request.amount
            if not request.advance_date_start:
                request.advance_date_start = fields.Date.context_today(request)

    def _is_employee_advance(self):
        self.ensure_one()
        return self.approval_type == "employee_advance" or (
            self.category_id and self.category_id.approval_type == "employee_advance"
        )

    def _get_request_employee(self):
        """Employee used for Company Loan / HR Responsible resolution."""
        self.ensure_one()
        if self.advance_employee_id:
            return self.advance_employee_id
        if self.request_owner_id:
            return self.env["hr.employee"].sudo().search(
                [("user_id", "=", self.request_owner_id.id)],
                limit=1,
            )
        return self.env["hr.employee"]

    def _apply_hr_responsible_approver(self):
        """Append the employee's HR Responsible as the last required approver."""
        for request in self:
            category = request.category_id
            if not category or not category.hr_responsible_approval:
                continue
            employee = request._get_request_employee().sudo()
            if not employee:
                continue
            # hr_responsible_id is a res.users on the employee profile (hr.version).
            user = employee.hr_responsible_id
            if not user:
                continue

            existing = request.approver_ids.filtered(lambda a: a.user_id == user)[:1]
            others = request.approver_ids.filtered(lambda a: a.user_id != user)
            commands = []
            seq = 10
            for approver in others.sorted(lambda a: (a.sequence or 0, a.id)):
                commands.append(Command.update(approver.id, {"sequence": seq}))
                seq += 10
            last_seq = seq
            if existing:
                commands.append(
                    Command.update(existing.id, {"required": True, "sequence": last_seq})
                )
            else:
                commands.append(
                    Command.create(
                        {
                            "user_id": user.id,
                            "required": True,
                            "sequence": last_seq,
                        }
                    )
                )
            if commands:
                request.update({"approver_ids": commands})

    @api.depends("category_id", "request_owner_id", "advance_employee_id")
    def _compute_approver_ids(self):
        super()._compute_approver_ids()
        self._apply_hr_responsible_approver()

    def action_confirm(self):
        self._apply_hr_responsible_approver()
        return super().action_confirm()

    def _ensure_company_loan_salary_defaults(self):
        """Fill missing salary fields before approve (backend or app)."""
        default_type = self._default_advance_input_type_id()
        for request in self.filtered(lambda r: r._is_employee_advance()):
            vals = {}
            if not request.advance_input_type_id and default_type:
                vals["advance_input_type_id"] = default_type.id
            if not request.advance_duration_type:
                vals["advance_duration_type"] = "one"
            if (not request.advance_monthly_amount or request.advance_monthly_amount <= 0) and request.amount:
                vals["advance_monthly_amount"] = request.amount
            if not request.advance_date_start:
                vals["advance_date_start"] = fields.Date.context_today(request)
            if vals:
                request.sudo().write(vals)

    def _advance_salary_fields_ready(self):
        self.ensure_one()
        if not self.advance_input_type_id:
            return False
        if not self.advance_duration_type:
            return False
        if not self.advance_monthly_amount or self.advance_monthly_amount <= 0:
            return False
        if not self.advance_date_start:
            return False
        if self.advance_duration_type == "limited":
            if not self.advance_total_amount or self.advance_total_amount < self.advance_monthly_amount:
                return False
        return True

    def _check_advance_salary_fields_for_approve(self):
        self._ensure_company_loan_salary_defaults()
        for request in self:
            if not request._is_employee_advance():
                continue
            if not request._advance_salary_fields_ready():
                raise UserError(
                    _(
                        "Before approving, set Salary Input Type, Duration, Monthly Amount, "
                        "Start Date, and Total Amount when Duration is Limited."
                    )
                )

    def _user_is_next_company_loan_approver(self):
        self.ensure_one()
        return self.can_current_user_decide

    def action_company_loan_approve(self):
        """Approve from employee Company Loans tab (current approver only)."""
        for request in self:
            if not request._is_employee_advance():
                raise UserError(_("This is not a loan request."))
            if not request._user_is_next_company_loan_approver():
                raise AccessError(_("You are not the next approver for this loan."))
            request.action_approve()
        return True

    def action_company_loan_refuse(self):
        """Refuse from employee Company Loans tab (current approver only)."""
        for request in self:
            if not request._is_employee_advance():
                raise UserError(_("This is not a loan request."))
            if not request._user_is_next_company_loan_approver():
                raise AccessError(_("You are not the next approver for this loan."))
            if hasattr(request, "action_refuse"):
                request.action_refuse()
            else:
                request.write({"request_status": "refused"})
        return True

    def action_approve(self, approver=None):
        advances = self.filtered(lambda r: r._is_employee_advance())
        advances._check_advance_salary_fields_for_approve()
        res = super().action_approve(approver)
        self._create_advance_salary_attachment_if_approved()
        return res

    def _action_force_approval(self):
        advances = self.filtered(lambda r: r._is_employee_advance())
        advances._check_advance_salary_fields_for_approve()
        res = super()._action_force_approval()
        self._create_advance_salary_attachment_if_approved()
        return res

    def _create_advance_salary_attachment_if_approved(self):
        self.invalidate_recordset(["request_status"])
        to_create = self.filtered(
            lambda r: r._is_employee_advance()
            and r.request_status == "approved"
            and not r.advance_salary_attachment_id
        )
        to_create._create_advance_salary_attachment()

    def _create_advance_salary_attachment(self):
        Attachment = self.env["hr.salary.attachment"].sudo()
        default_type = self._default_advance_input_type_id()
        for request in self:
            employee = request.advance_employee_id
            if not employee and request.request_owner_id:
                employee = self.env["hr.employee"].sudo().search(
                    [("user_id", "=", request.request_owner_id.id)],
                    limit=1,
                )
            if not employee:
                raise UserError(_("Cannot create a salary adjustment without an employee."))
            request._check_advance_salary_fields_for_approve()
            input_type = request.advance_input_type_id or default_type
            if not input_type:
                raise UserError(
                    _("Loan salary input type (com_lon) is not configured.")
                )
            vals = {
                "employee_ids": [fields.Command.set(employee.ids)],
                "company_id": employee.company_id.id or request.company_id.id,
                "other_input_type_id": input_type.id,
                "monthly_amount": request.advance_monthly_amount,
                "duration_type": request.advance_duration_type,
                "date_start": request.advance_date_start,
                "description": request.advance_reason or request.name or _("Loan"),
            }
            if request.advance_duration_type == "limited":
                vals["total_amount"] = request.advance_total_amount
            attachment = Attachment.create(vals)
            request.sudo().write({"advance_salary_attachment_id": attachment.id})

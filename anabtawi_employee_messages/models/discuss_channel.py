# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Command


class DiscussChannel(models.Model):
    _inherit = "discuss.channel"

    channel_type = fields.Selection(
        selection_add=[("employee_hr", "Employee HR Message")],
        ondelete={"employee_hr": "cascade"},
    )
    employee_id = fields.Many2one(
        "hr.employee",
        string="Employee",
        index=True,
        ondelete="cascade",
        help="Portal/internal employee this HR conversation belongs to.",
    )

    _sql_constraints = [
        (
            "anabtawi_employee_hr_employee_uniq",
            "unique(employee_id)",
            "Each employee can have only one Employees Messages channel.",
        ),
    ]

    @api.model
    def _anabtawi_employee_hr_admin_partners(self):
        """Partners for Employees Messages Administrators + Settings admins."""
        Users = self.env["res.users"].sudo()
        admins = Users.search([("active", "=", True), ("share", "=", False)]).filtered(
            lambda user: user.has_group("anabtawi_employee_messages.group_employee_message_manager")
            or user.has_group("base.group_system")
        )
        return admins.mapped("partner_id")

    @api.model
    def _anabtawi_sync_all_employee_hr_admin_members(self):
        """Ensure admins are members of every existing employee_hr channel."""
        channels = self.sudo().search([("channel_type", "=", "employee_hr"), ("employee_id", "!=", False)])
        for channel in channels:
            employee = channel.employee_id
            if not employee.user_id or not employee.hr_responsible_id:
                continue
            if not employee.user_id.partner_id or not employee.hr_responsible_id.partner_id:
                continue
            channel._anabtawi_sync_employee_hr_members(
                employee.user_id.partner_id,
                employee.hr_responsible_id.partner_id,
            )

    @api.model
    def _anabtawi_get_or_create_employee_hr_channel(self, employee):
        """Return the Discuss channel for this employee ↔ HR Responsible (+ admins).

        Safe for portal employees: created/updated with sudo by the Mobile API.
        """
        employee = employee.sudo()
        if not employee:
            raise UserError(_("An employee is required."))
        if not employee.user_id or not employee.user_id.partner_id:
            raise UserError(
                _("Employee %(name)s has no linked user/partner for messaging.")
                % {"name": employee.name}
            )
        hr_user = employee.hr_responsible_id
        if not hr_user or not hr_user.partner_id:
            raise UserError(
                _(
                    "No HR Responsible is set on %(employee)s. "
                    "Ask HR to set HR Responsible on the employee profile."
                )
                % {"employee": employee.name}
            )

        Channel = self.sudo()
        channel = Channel.search([
            ("channel_type", "=", "employee_hr"),
            ("employee_id", "=", employee.id),
        ], limit=1)
        employee_partner = employee.user_id.partner_id
        hr_partner = hr_user.partner_id

        if not channel:
            member_cmds = [
                Command.create({"partner_id": employee_partner.id}),
                Command.create({"partner_id": hr_partner.id}),
            ]
            # Deduplicate if HR is also an admin.
            seen = {employee_partner.id, hr_partner.id}
            for partner in Channel._anabtawi_employee_hr_admin_partners():
                if partner.id in seen:
                    continue
                seen.add(partner.id)
                member_cmds.append(Command.create({"partner_id": partner.id}))
            channel = Channel.create({
                "name": employee.name,
                "channel_type": "employee_hr",
                "employee_id": employee.id,
                "channel_member_ids": member_cmds,
            })
        channel._anabtawi_sync_employee_hr_members(employee_partner, hr_partner)
        if channel.name != employee.name:
            channel.write({"name": employee.name})
        return channel

    def _anabtawi_sync_employee_hr_members(self, employee_partner, hr_partner):
        """Keep employee + HR Responsible + Employees Messages admins as members."""
        self.ensure_one()
        admin_partners = self._anabtawi_employee_hr_admin_partners()
        wanted = {employee_partner.id, hr_partner.id} | set(admin_partners.ids)
        for member in self.channel_member_ids:
            partner = member.partner_id
            if not partner:
                continue
            if partner.id not in wanted:
                member.unlink()
        existing_partner_ids = set(self.channel_member_ids.partner_id.ids)
        to_add = [
            Command.create({"partner_id": partner_id})
            for partner_id in wanted
            if partner_id not in existing_partner_ids
        ]
        if to_add:
            self.write({"channel_member_ids": to_add})
        # Keep conversations visible in Discuss (is_pinned requires empty unpin_dt).
        self.channel_member_ids.filtered("unpin_dt").write({"unpin_dt": False})

    @api.model
    def _member_based_naming_channel_types(self):
        return super()._member_based_naming_channel_types() + ["employee_hr"]

    @api.model
    def _get_channels_as_member(self):
        channels = super()._get_channels_as_member()
        user = self.env.user
        if user.has_group("anabtawi_employee_messages.group_employee_message_manager") or user.has_group(
            "base.group_system"
        ):
            # Admins see every Employees Messages channel; ensure membership so they can reply.
            extra = self.sudo().search([("channel_type", "=", "employee_hr")])
            partner = user.partner_id
            for channel in extra:
                if partner and partner not in channel.channel_member_ids.partner_id:
                    channel.sudo().write({
                        "channel_member_ids": [Command.create({"partner_id": partner.id})],
                    })
            channels |= extra
        return channels


class HrEmployee(models.Model):
    _inherit = "hr.employee"

    def write(self, vals):
        res = super().write(vals)
        if "hr_responsible_id" in vals or "user_id" in vals or "name" in vals:
            Channel = self.env["discuss.channel"].sudo()
            for employee in self:
                channel = Channel.search([
                    ("channel_type", "=", "employee_hr"),
                    ("employee_id", "=", employee.id),
                ], limit=1)
                if not channel:
                    continue
                if not employee.user_id or not employee.hr_responsible_id:
                    continue
                if not employee.user_id.partner_id or not employee.hr_responsible_id.partner_id:
                    continue
                channel._anabtawi_sync_employee_hr_members(
                    employee.user_id.partner_id,
                    employee.hr_responsible_id.partner_id,
                )
                if channel.name != employee.name:
                    channel.write({"name": employee.name})
        return res

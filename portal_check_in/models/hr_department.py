# -*- coding: utf-8 -*-

import ipaddress
import re

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class HrDepartment(models.Model):
    _inherit = "hr.department"

    attendance_ip_enforce = fields.Boolean(
        string="Restrict Attendance by Network IP",
        help="If enabled, employees in this department (and child departments that do not set their own IP rule) "
             "can check in and check out only from the allowed public IP addresses. GPS geofence is skipped.",
    )
    attendance_allowed_ips = fields.Char(
        string="Allowed IP Addresses",
        help="Public IP address(es) of the allowed network. Separate multiple values with comma, space, or a new line. "
             "CIDR ranges are also accepted, e.g. 203.0.113.0/24.",
    )

    def _parsed_attendance_allowed_networks(self):
        """Return a list of ip_network objects from attendance_allowed_ips."""
        self.ensure_one()
        networks = []
        for token in re.split(r"[\s,;]+", self.attendance_allowed_ips or ""):
            token = token.strip()
            if not token:
                continue
            try:
                networks.append(ipaddress.ip_network(token, strict=False))
            except ValueError as exc:
                raise ValidationError(_(
                    "Invalid IP address or range on department %(dept)s: %(ip)s",
                    dept=self.display_name,
                    ip=token,
                )) from exc
        return networks

    def _attendance_ip_is_allowed(self, client_ip):
        self.ensure_one()
        if not client_ip:
            return False
        try:
            address = ipaddress.ip_address(str(client_ip).strip())
        except ValueError:
            return False
        if getattr(address, "ipv4_mapped", None):
            address = address.ipv4_mapped
        for network in self._parsed_attendance_allowed_networks():
            if address in network:
                return True
        return False

    @api.constrains("attendance_ip_enforce", "attendance_allowed_ips")
    def _check_attendance_allowed_ips(self):
        for department in self:
            if not department.attendance_ip_enforce:
                continue
            networks = department._parsed_attendance_allowed_networks()
            if not networks:
                raise ValidationError(_(
                    "Set at least one allowed IP address on department %s.",
                    department.display_name,
                ))

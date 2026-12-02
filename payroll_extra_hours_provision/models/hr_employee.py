# -*- coding: utf-8 -*-
from odoo import fields, models, _


class HrEmployee(models.Model):
    _inherit = 'hr.employee'

    peh_provision_count = fields.Integer(
        string="Extra Hours Provisions", compute='_compute_peh_provision_count')

    def _compute_peh_provision_count(self):
        Log = self.env['pfr.extra.hours.provision']
        for emp in self:
            emp.peh_provision_count = Log.search_count([('employee_id', '=', emp.id)]) if emp.id else 0

    def action_open_extra_hours_provisions(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _("Extra Hours Provisions"),
            'res_model': 'pfr.extra.hours.provision',
            'view_mode': 'list,form',
            'domain': [('employee_id', '=', self.id)],
            'context': {'default_employee_id': self.id},
        }

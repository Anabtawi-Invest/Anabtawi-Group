# -*- coding: utf-8 -*-
from odoo import api, fields, models, _


class PfrExtraHoursProvision(models.Model):
    _name = 'pfr.extra.hours.provision'
    _description = 'Extra Hours OT Provision'
    _order = 'date desc, id desc'
    _rec_name = 'display_name'

    display_name = fields.Char(compute='_compute_display_name', store=True)
    employee_id = fields.Many2one(
        'hr.employee', string="Employee", required=True, index=True, ondelete='cascade')
    company_id = fields.Many2one(
        'res.company', string="Company", required=True, index=True,
        default=lambda self: self.env.company)
    payslip_id = fields.Many2one(
        'hr.payslip', string="Payslip", ondelete='set null', index=True)
    date = fields.Date(string="Date", required=True, index=True)
    period_label = fields.Char(string="Period", index=True)
    remaining_hours = fields.Float(string="Remaining Extra Hours", digits=(16, 2))
    provision_amount = fields.Monetary(
        string="Provision Liability", currency_field='currency_id',
        help="Full Extra Hours monetary liability after this payslip.")
    delta_amount = fields.Monetary(
        string="Journal Amount", currency_field='currency_id',
        help="Positive = accrue (Dr Expense / Cr Provision). Negative = reverse.")
    currency_id = fields.Many2one(
        'res.currency', related='company_id.currency_id', store=True, readonly=True)
    move_id = fields.Many2one('account.move', string="Journal Entry", readonly=True, copy=False)
    reversal_move_id = fields.Many2one(
        'account.move', string="Reversal Entry", readonly=True, copy=False)
    move_state = fields.Selection(related='move_id.state', string="Journal State")
    state = fields.Selection(
        [
            ('draft', 'Draft'),
            ('posted', 'Posted'),
            ('reversed', 'Reversed'),
            ('cancelled', 'Cancelled'),
        ],
        string="Status", default='draft', required=True, index=True, copy=False)
    note = fields.Char(string="Note")

    @api.depends('employee_id', 'period_label', 'delta_amount')
    def _compute_display_name(self):
        for rec in self:
            emp = rec.employee_id.name or _('Employee')
            period = rec.period_label or ''
            rec.display_name = f"Extra Hours Provision: {period} - {emp}".strip(' -')

    def action_open_move(self):
        self.ensure_one()
        move = self.move_id
        if not move:
            return False
        return {
            'type': 'ir.actions.act_window',
            'name': _("Journal Entry"),
            'res_model': 'account.move',
            'res_id': move.id,
            'view_mode': 'form',
            'target': 'current',
        }

    def action_open_payslip(self):
        self.ensure_one()
        if not self.payslip_id:
            return False
        return {
            'type': 'ir.actions.act_window',
            'name': _("Payslip"),
            'res_model': 'hr.payslip',
            'res_id': self.payslip_id.id,
            'view_mode': 'form',
            'target': 'current',
        }

    def action_post_move(self):
        for rec in self.filtered(lambda r: r.move_id and r.move_id.state == 'draft'):
            rec.move_id.action_post()
            rec.state = 'posted'
        return True

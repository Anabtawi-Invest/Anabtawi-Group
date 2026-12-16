# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import UserError

from .htor_arabic import normalize_arabic_name


class HtorImportLine(models.Model):
    _name = 'htor.import.line'
    _description = 'HTOR Opening Balance Import Line'
    _order = 'match_status, raw_arabic_name'

    run_id = fields.Many2one('htor.run', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='run_id.company_id', store=True)
    raw_arabic_name = fields.Char(required=True)
    normalized_name = fields.Char(index=True)
    employee_id = fields.Many2one(
        'hr.employee', string='Matched Employee',
        help='Set manually to resolve ambiguous matches.')
    employee_company_id = fields.Many2one(
        'res.company', string='Employee Company',
        help='Taken from the matched Odoo employee — not from Excel.')
    candidate_ids = fields.Many2many(
        'hr.employee', 'htor_import_line_candidate_rel',
        'line_id', 'employee_id', string='Ambiguous Candidates')
    match_status = fields.Selection([
        ('matched', 'Matched'),
        ('unmatched', 'Unmatched'),
        ('ambiguous', 'Ambiguous'),
        ('duplicate', 'Duplicate'),
        ('manual', 'Manual'),
    ], default='unmatched', required=True, index=True)
    open_extra_h = fields.Float(string='Extra Hours Opening (h)', digits=(16, 4))
    open_pto_h = fields.Float(string='PTO Opening (h)', digits=(16, 4))
    open_annual_regular_d = fields.Float(string='Annual Regular Opening (d)', digits=(16, 4))
    note = fields.Char()

    @api.onchange('employee_id')
    def _onchange_employee_id(self):
        for line in self:
            if line.employee_id:
                line.employee_company_id = line.employee_id.company_id
                line.match_status = 'manual'
                line.note = _('Manually matched.')
                line.normalized_name = normalize_arabic_name(
                    line.employee_id.name_arabic
                    if 'name_arabic' in line.employee_id._fields and line.employee_id.name_arabic
                    else line.employee_id.name
                ) or line.normalized_name
            else:
                line.employee_company_id = False

    def action_set_manual_match(self):
        for line in self:
            if not line.employee_id:
                raise UserError(_('Select an employee before confirming the manual match.'))
            line.write({
                'match_status': 'manual',
                'employee_company_id': line.employee_id.company_id.id,
                'note': _('Manually matched by %s.') % self.env.user.name,
            })
        return True

    def action_clear_match(self):
        self.write({
            'employee_id': False,
            'employee_company_id': False,
            'match_status': 'unmatched',
            'note': _('Match cleared.'),
            'candidate_ids': [(5, 0, 0)],
        })
        return True

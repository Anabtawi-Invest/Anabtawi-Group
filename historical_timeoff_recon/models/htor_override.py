# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import UserError


class HtorOverride(models.Model):
    _name = 'htor.override'
    _description = 'HTOR Manual Input Override'
    _order = 'id desc'

    run_id = fields.Many2one('htor.run', required=True, ondelete='cascade', index=True)
    employee_line_id = fields.Many2one('htor.employee', required=True, ondelete='cascade', index=True)
    field_name = fields.Char(required=True)
    original_value = fields.Char()
    new_value = fields.Char(required=True)
    reason = fields.Text(required=True)
    user_id = fields.Many2one('res.users', default=lambda self: self.env.user, required=True)
    override_date = fields.Datetime(default=fields.Datetime.now, required=True)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not (vals.get('reason') or '').strip():
                raise UserError(_('A reason is required for every manual override.'))
        records = super().create(vals_list)
        # Exception-review overrides recalculate a single employee in place.
        # Do not invalidate the whole run for those decisions.
        if self.env.context.get('htor_skip_run_invalidate'):
            return records
        # Manual override edits invalidate calculation — push run back.
        runs = records.mapped('run_id').filtered(
            lambda r: r.state in ('calculated', 'reviewed', 'approved'))
        if runs:
            runs.write({'state': 'validated'})
        return records

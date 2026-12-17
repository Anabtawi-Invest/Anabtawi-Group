# -*- coding: utf-8 -*-
"""Immutable Preview approval snapshot for HTOR Apply protection.

Frozen at Approve. Apply compares live Odoo balances to this snapshot and
posts the frozen correction amounts only — never silent live recalc.
"""
from odoo import api, fields, models, _
from odoo.exceptions import UserError

from .htor_constants import DAILY_HOURS

BALANCE_EPS = 0.0001


class HtorPreviewSnapshot(models.Model):
    _name = 'htor.preview.snapshot'
    _description = 'HTOR Approved Preview Snapshot'
    _order = 'id desc'

    run_id = fields.Many2one('htor.run', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='run_id.company_id', store=True)
    name = fields.Char(required=True)
    state = fields.Selection([
        ('active', 'Active'),
        ('superseded', 'Superseded'),
        ('applied', 'Applied'),
    ], default='active', required=True, index=True)
    calculation_version = fields.Integer(required=True, index=True)
    settings_snapshot = fields.Text(readonly=True)
    calculated_at = fields.Datetime(readonly=True)
    calculated_by = fields.Many2one('res.users', readonly=True)
    approved_at = fields.Datetime(readonly=True)
    approved_by = fields.Many2one('res.users', readonly=True)
    source_identifiers = fields.Text(
        readonly=True,
        help='JSON: run name, excel attachment, employee line ids, timestamps.')
    line_ids = fields.One2many('htor.preview.snapshot.line', 'snapshot_id', string='Lines')
    line_count = fields.Integer(compute='_compute_line_count')
    note = fields.Text(readonly=True)

    @api.depends('line_ids')
    def _compute_line_count(self):
        for rec in self:
            rec.line_count = len(rec.line_ids)

    def write(self, vals):
        # Immutable after freeze: only allow controlled state transitions + note append on supersede.
        allowed_keys = {'state', 'note'}
        if not self.env.context.get('htor_snapshot_force_write'):
            forbidden = set(vals) - allowed_keys
            if forbidden:
                raise UserError(_(
                    'Approved Preview Snapshot is immutable. Cannot modify: %s'
                ) % ', '.join(sorted(forbidden)))
            if 'state' in vals:
                for rec in self:
                    new_state = vals['state']
                    if rec.state == 'active' and new_state in ('superseded', 'applied'):
                        continue
                    if rec.state == new_state:
                        continue
                    raise UserError(_(
                        'Invalid snapshot state transition %(old)s → %(new)s.',
                        old=rec.state, new=new_state,
                    ))
        return super().write(vals)

    def unlink(self):
        if not self.env.context.get('htor_snapshot_force_write'):
            raise UserError(_('Approved Preview Snapshot cannot be deleted.'))
        return super().unlink()

    def action_open_lines(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Approved Preview Snapshot'),
            'res_model': 'htor.preview.snapshot.line',
            'view_mode': 'list,form',
            'domain': [('snapshot_id', '=', self.id)],
            'context': {'default_snapshot_id': self.id},
        }


class HtorPreviewSnapshotLine(models.Model):
    _name = 'htor.preview.snapshot.line'
    _description = 'HTOR Approved Preview Snapshot Line'
    _order = 'employee_name, id'

    snapshot_id = fields.Many2one(
        'htor.preview.snapshot', required=True, ondelete='cascade', index=True)
    run_id = fields.Many2one(related='snapshot_id.run_id', store=True, index=True)
    employee_line_id = fields.Many2one('htor.employee', required=True, ondelete='cascade', index=True)
    employee_id = fields.Many2one('hr.employee', required=True, index=True)
    employee_name = fields.Char(required=True)
    hire_date = fields.Date()
    termination_date = fields.Date()

    # Frozen reconstructed closings
    recon_extra_h = fields.Float(digits=(16, 4))
    recon_pto_h = fields.Float(digits=(16, 4))
    recon_annual_regular_d = fields.Float(digits=(16, 4))
    recon_annual_accrual_d = fields.Float(digits=(16, 4))
    recon_annual_d = fields.Float(digits=(16, 4))

    # Frozen Odoo balances used for correction deltas (immutable at Approve)
    odoo_extra_h = fields.Float(digits=(16, 4))
    odoo_pto_h = fields.Float(digits=(16, 4))
    odoo_annual_d = fields.Float(digits=(16, 4))

    # Frozen proposed corrections (weighted Extra/PTO hours; Annual days)
    corr_extra_h = fields.Float(
        digits=(16, 4),
        help='Already weighted Extra hours. Do not ×1.25 again at Apply.')
    corr_pto_h = fields.Float(
        digits=(16, 4),
        help='Already weighted PTO hours. Do not ×1.5 again at Apply.')
    corr_annual_d = fields.Float(
        digits=(16, 4),
        help='Annual correction in days. No OT/PH multiplier.')

    units_note = fields.Char(
        default='extra_h/pto_h weighted; annual_d days; no re-multiply at Apply',
        readonly=True)

    def write(self, vals):
        if not self.env.context.get('htor_snapshot_force_write'):
            raise UserError(_(
                'Approved Preview Snapshot lines are immutable and cannot be edited.'
            ))
        return super().write(vals)

    def unlink(self):
        if not self.env.context.get('htor_snapshot_force_write'):
            raise UserError(_('Approved Preview Snapshot lines cannot be deleted.'))
        return super().unlink()


def _read_live_odoo_balances(line):
    """Read-only live Odoo Extra/PTO hours and Annual days for one employee line."""
    run = line.run_id
    emp = line.employee_id
    settlement = line.env['pfr.settlement'].sudo()
    types = settlement.leave_types(emp.company_id or run.company_id)
    type_ids = list((types['extra'] | types['pto'] | types['annual']).ids)
    end_date = line.termination_date or run.date_to
    try:
        bal = settlement.balance_hours([emp.id], type_ids, target_date=end_date)
    except TypeError:
        bal = settlement.balance_hours([emp.id], type_ids)
    e = sum(bal.get((emp.id, t), 0.0) for t in types['extra'].ids)
    p = sum(bal.get((emp.id, t), 0.0) for t in types['pto'].ids)
    a_h = sum(bal.get((emp.id, t), 0.0) for t in types['annual'].ids)
    return round(e, 4), round(p, 4), round(a_h / DAILY_HOURS, 4)

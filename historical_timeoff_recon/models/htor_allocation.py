# -*- coding: utf-8 -*-
from odoo import fields, models, _
from odoo.exceptions import UserError


class HtorAllocation(models.Model):
    _name = 'htor.allocation'
    _description = 'HTOR Corrective Allocation Audit'
    _order = 'id desc'

    run_id = fields.Many2one('htor.run', required=True, ondelete='cascade', index=True)
    employee_line_id = fields.Many2one('htor.employee', required=True, ondelete='cascade')
    company_id = fields.Many2one(related='run_id.company_id', store=True)
    employee_id = fields.Many2one(related='employee_line_id.employee_id', store=True)
    leave_type_id = fields.Many2one('hr.leave.type', required=True)
    allocation_id = fields.Many2one('hr.leave.allocation', string='Odoo Allocation')
    kind = fields.Selection([
        ('extra', 'Extra Hours'),
        ('pto', 'Paid Time Off'),
        ('annual', 'Annual Leave'),
    ], required=True)
    correction_days = fields.Float(digits=(16, 4))
    reconstructed = fields.Float(digits=(16, 4))
    odoo_actual = fields.Float(digits=(16, 4))
    calculation_version = fields.Integer()
    effective_date = fields.Date()
    state = fields.Selection([
        ('applied', 'Applied'),
        ('rolled_back', 'Rolled Back'),
        ('blocked', 'Blocked'),
    ], default='applied', required=True)
    rollback_note = fields.Text()

    def _htor_rollback(self):
        for rec in self.filtered(lambda a: a.state == 'applied'):
            alloc = rec.allocation_id
            if not alloc:
                rec.write({'state': 'rolled_back', 'rollback_note': _('No allocation linked.')})
                continue
            # Block if leaves consumed against this allocation when link exists
            Leave = self.env['hr.leave'].sudo()
            domain = [
                ('employee_id', '=', rec.employee_id.id),
                ('holiday_status_id', '=', rec.leave_type_id.id),
                ('state', '=', 'validate'),
            ]
            if 'holiday_allocation_id' in Leave._fields:
                used = Leave.search(domain + [('holiday_allocation_id', '=', alloc.id)], limit=1)
                if used:
                    raise UserError(_(
                        'Cannot auto-rollback allocation %(a)s for %(e)s — leave consumption exists.',
                        a=alloc.id, e=rec.employee_id.name,
                    ))
            try:
                if alloc.state == 'validate':
                    # Refuse / unlink only HTOR-created allocation
                    alloc.action_refuse() if hasattr(alloc, 'action_refuse') else alloc.write({'state': 'refuse'})
                alloc.unlink()
                rec.write({'state': 'rolled_back', 'rollback_note': _('Allocation removed.')})
            except Exception as exc:
                raise UserError(_(
                    'Rollback failed for %(e)s: %(err)s',
                    e=rec.employee_id.name, err=exc,
                )) from exc

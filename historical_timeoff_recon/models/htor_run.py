# -*- coding: utf-8 -*-
import json

from odoo import api, fields, models, _
from odoo.exceptions import UserError

from .htor_constants import OT_RATE, PH_RATE, DAILY_HOURS, HOURLY_DIVISOR


class HtorRun(models.Model):
    _name = 'htor.run'
    _description = 'Historical Time-Off Reconciliation Run'
    _order = 'id desc'
    _inherit = ['mail.thread', 'mail.activity.mixin']

    name = fields.Char(required=True, tracking=True, default=lambda self: _('New'))
    company_id = fields.Many2one(
        'res.company', required=True, tracking=True,
        default=lambda self: self.env.company)
    date_from = fields.Date(required=True, tracking=True)
    date_to = fields.Date(required=True, tracking=True)
    state = fields.Selection([
        ('draft', 'Draft'),
        ('imported', 'Imported'),
        ('validated', 'Validated'),
        ('calculated', 'Calculated'),
        ('reviewed', 'Reviewed'),
        ('approved', 'Approved'),
        ('applied', 'Applied'),
        ('rolled_back', 'Rolled Back'),
    ], default='draft', required=True, tracking=True, copy=False)

    settings_snapshot = fields.Text(
        string='Settings Snapshot', copy=False, readonly=True,
        help='Immutable JSON of rates and priority used for this run.')
    excel_attachment_id = fields.Many2one('ir.attachment', string='Source Excel', copy=False)
    calculation_version = fields.Integer(default=0, copy=False)
    calculated_at = fields.Datetime(readonly=True, copy=False)
    calculated_by = fields.Many2one('res.users', readonly=True, copy=False)
    approved_at = fields.Datetime(readonly=True, copy=False)
    approved_by = fields.Many2one('res.users', readonly=True, copy=False)
    applied_at = fields.Datetime(readonly=True, copy=False)
    applied_by = fields.Many2one('res.users', readonly=True, copy=False)

    import_line_ids = fields.One2many('htor.import.line', 'run_id', string='Import Lines')
    employee_ids = fields.One2many('htor.employee', 'run_id', string='Employees')
    exception_ids = fields.One2many('htor.exception', 'run_id', string='Exceptions')
    allocation_ids = fields.One2many('htor.allocation', 'run_id', string='Corrective Allocations')

    employee_count = fields.Integer(compute='_compute_stats')
    exception_count = fields.Integer(compute='_compute_stats')
    review_pending_count = fields.Integer(compute='_compute_stats')
    positive_corr_count = fields.Integer(compute='_compute_stats')
    negative_corr_count = fields.Integer(compute='_compute_stats')
    note = fields.Text()

    @api.depends('employee_ids', 'employee_ids.corr_extra_h', 'employee_ids.corr_pto_h',
                 'employee_ids.corr_annual_d', 'exception_ids',
                 'exception_ids.requires_review', 'exception_ids.resolved')
    def _compute_stats(self):
        for run in self:
            emps = run.employee_ids
            run.employee_count = len(emps)
            run.exception_count = len(run.exception_ids)
            run.review_pending_count = len(run.exception_ids.filtered(
                lambda e: e.requires_review and not e.resolved))
            pos = neg = 0
            for e in emps:
                total = (e.corr_extra_h or 0.0) + (e.corr_pto_h or 0.0) + (e.corr_annual_d or 0.0) * DAILY_HOURS
                if total > 0.01:
                    pos += 1
                elif total < -0.01:
                    neg += 1
            run.positive_corr_count = pos
            run.negative_corr_count = neg

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code('htor.run') or _('HTOR')
            vals['settings_snapshot'] = json.dumps(self._default_settings_snapshot(), sort_keys=True)
        return super().create(vals_list)

    @api.model
    def _default_settings_snapshot(self):
        return {
            'ot_rate': OT_RATE,
            'ph_rate': PH_RATE,
            'daily_hours': DAILY_HOURS,
            'hourly_divisor': HOURLY_DIVISOR,
            'annual_consume_order': 'regular_then_accrual',
            'settlement_priority': ['extra', 'pto', 'annual', 'cash'],
            'compensation': 'fold_into_closing_once',
            'actual_odoo': 'full_dashboard',
            'payslip_writes': False,
        }

    def action_reset_draft(self):
        for run in self:
            if run.state == 'applied':
                raise UserError(_('Rollback allocations before resetting an applied run.'))
            run.write({'state': 'draft'})

    def action_mark_imported(self):
        """Prefer action_import_excel (parses the file). Kept for workflow compatibility."""
        self.write({'state': 'imported'})

    def action_mark_reviewed(self):
        self.filtered(lambda r: r.state == 'calculated').write({'state': 'reviewed'})

    def action_approve(self):
        for run in self:
            if run.state not in ('reviewed', 'calculated'):
                raise UserError(_('Run must be calculated/reviewed before approval.'))
            blocking = run.exception_ids.filtered('blocking')
            if blocking:
                raise UserError(_('Resolve blocking exceptions before approval.'))
            pending_review = run.exception_ids.filtered(
                lambda e: e.requires_review and not e.resolved)
            if pending_review:
                raise UserError(_(
                    'Resolve %(n)s pending employee-level review exception(s) '
                    'before approval. Open Exception Review Queue.',
                    n=len(pending_review),
                ))
            run.write({
                'state': 'approved',
                'approved_at': fields.Datetime.now(),
                'approved_by': self.env.uid,
            })

    def action_open_review_queue(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Exception Review Queue'),
            'res_model': 'htor.exception',
            'view_mode': 'list,form',
            'domain': [
                ('run_id', '=', self.id),
                ('requires_review', '=', True),
            ],
            'context': {
                'search_default_unresolved': 1,
                'default_run_id': self.id,
            },
        }

    def action_calculate(self):
        """Recalculate all employees. Payslips are never written."""
        self.ensure_one()
        if self.state not in ('validated', 'calculated', 'reviewed'):
            raise UserError(_('Validate the import before calculating.'))
        self.employee_ids._htor_calculate()
        self.write({
            'state': 'calculated',
            'calculation_version': self.calculation_version + 1,
            'calculated_at': fields.Datetime.now(),
            'calculated_by': self.env.uid,
            'settings_snapshot': json.dumps(self._default_settings_snapshot(), sort_keys=True),
        })
        return True

    def action_apply_corrections(self):
        self.ensure_one()
        if self.state != 'approved':
            raise UserError(_('Only approved runs can apply corrections.'))
        if self.allocation_ids.filtered(lambda a: a.state == 'applied'):
            raise UserError(_('Corrections already applied for this run.'))
        self.employee_ids._htor_apply_corrections()
        self.write({
            'state': 'applied',
            'applied_at': fields.Datetime.now(),
            'applied_by': self.env.uid,
        })
        return True

    def action_rollback(self):
        self.ensure_one()
        if self.state != 'applied':
            raise UserError(_('Only applied runs can be rolled back.'))
        self.allocation_ids._htor_rollback()
        self.write({'state': 'rolled_back'})
        return True

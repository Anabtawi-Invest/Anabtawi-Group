# -*- coding: utf-8 -*-
import json

from odoo import api, fields, models, _
from odoo.exceptions import UserError

REVIEW_CODES = (
    'term_date_mismatch',
    'identity_confirmation',
    'accrual_plan_company_mismatch',
    'pto_rest_ot_discrepancy',
    'odoo_annual_balance_drift',
)

BALANCE_REVIEW_CODES = (
    'pto_rest_ot_discrepancy',
    'odoo_annual_balance_drift',
)

# Blocking Apply/Approve until Draft/Verify termination settlements are validated.
PENDING_TERM_CODE = 'pending_termination_settlement'


class HtorException(models.Model):
    _name = 'htor.exception'
    _description = 'HTOR Exception'
    _order = 'requires_review desc, resolved asc, id desc'

    run_id = fields.Many2one('htor.run', required=True, ondelete='cascade', index=True)
    employee_line_id = fields.Many2one('htor.employee', ondelete='cascade', index=True)
    company_id = fields.Many2one(related='run_id.company_id', store=True)
    employee_id = fields.Many2one(
        related='employee_line_id.employee_id', store=True, readonly=True)
    employee_company_id = fields.Many2one(
        related='employee_line_id.employee_company_id', store=True, readonly=True)
    code = fields.Char(required=True, index=True)
    name = fields.Char(required=True)
    blocking = fields.Boolean(default=False)
    requires_review = fields.Boolean(
        default=False, index=True,
        help='Must be explicitly resolved by a reviewer before run approval.')
    resolved = fields.Boolean(default=False, index=True)
    resolved_by = fields.Many2one('res.users', readonly=True)
    resolved_at = fields.Datetime(readonly=True)

    # Evidence for balance / source-data reviews (immutable after create)
    affected_period = fields.Char(
        readonly=True,
        help='Affected month or date range for the review case.')
    previous_value = fields.Char(
        readonly=True, string='Previous Value',
        help='Previous weighted PTO hours or Odoo Annual days.')
    current_value = fields.Char(
        readonly=True, string='Current Value',
        help='Current weighted PTO hours or Odoo Annual days.')
    difference_value = fields.Char(
        readonly=True, string='Difference',
        help='Current − previous (hours or days).')
    evidence_json = fields.Text(
        readonly=True,
        help='JSON: months, attendance/work records, source identifiers.')
    review_status = fields.Selection([
        ('pending', 'Pending Review'),
        ('confirmed_source', 'Source Confirmed'),
        ('rejected_source', 'Source Rejected'),
        ('recalc_requested', 'Recalculation Requested'),
        ('resolved_other', 'Resolved'),
    ], default='pending', required=True, index=True)
    review_decision = fields.Selection([
        ('confirm_source', 'Confirm source data is correct'),
        ('reject_source', 'Reject source data as incorrect'),
        ('request_recalc', 'Request recalculation'),
        # Legacy/other codes
        ('term_confirmed', 'Termination date confirmed'),
        ('identity_confirmed', 'Identity confirmed'),
        ('identity_rejected', 'Identity rejected'),
        ('plan_selected', 'Accrual plan selected'),
    ], readonly=True)
    review_decision_reason = fields.Text(readonly=True)
    review_decision_by = fields.Many2one('res.users', readonly=True)
    review_decision_at = fields.Datetime(readonly=True)

    # Snapshot fields for the dedicated review report
    departure_date = fields.Date(
        related='employee_line_id.departure_date_system', readonly=True)
    contract_date_end = fields.Date(
        related='employee_line_id.contract_date_end', readonly=True)
    confirmed_termination_date = fields.Date(
        related='employee_line_id.termination_date', readonly=True)
    termination_override = fields.Boolean(
        related='employee_line_id.termination_override', readonly=True)
    identity_confirmed = fields.Boolean(
        related='employee_line_id.identity_confirmed', readonly=True)
    allocation_plan_id = fields.Many2one(
        related='employee_line_id.allocation_accrual_plan_id', readonly=True)
    allocation_plan_company_id = fields.Many2one(
        related='employee_line_id.allocation_accrual_plan_company_id', readonly=True)
    accrual_plan_override_id = fields.Many2one(
        related='employee_line_id.accrual_plan_override_id', readonly=True)

    def action_refresh_pending_term_status(self):
        """Re-scan Draft/Verify termination slips; auto-resolve if settlements posted."""
        self.ensure_one()
        if self.code != PENDING_TERM_CODE:
            raise UserError(_('Refresh applies only to pending termination settlement cases.'))
        if not self.run_id:
            raise UserError(_('Missing HTOR run on this exception.'))
        self.run_id._htor_sync_pending_termination_exceptions()
        self.invalidate_recordset()
        if self.resolved:
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': _('Resolved'),
                    'message': _(
                        'No pending termination settlement remains. '
                        'Calculate and approve a new Preview before Apply.'
                    ),
                    'type': 'success',
                },
            }
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Still pending'),
                'message': _(
                    'Draft/Verify termination payslip still has pending Time Off '
                    'effects. Validate the payslip first.'
                ),
                'type': 'warning',
            },
        }

    def action_open_review_wizard(self):
        self.ensure_one()
        if self.code == PENDING_TERM_CODE:
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': _('Cannot override'),
                    'message': _(
                        'Pending termination settlements are resolved only by '
                        'validating the payslip (then Calculate + new Preview). '
                        'Use Refresh pending status after Validate.'
                    ),
                    'type': 'warning',
                },
            }
        if self.code not in REVIEW_CODES:
            return False
        if self.resolved:
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': _('Already resolved'),
                    'message': _('This exception was already resolved.'),
                    'type': 'warning',
                },
            }
        return {
            'type': 'ir.actions.act_window',
            'name': _('Review Exception'),
            'res_model': 'htor.exception.review.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_exception_id': self.id,
                'default_run_id': self.run_id.id,
                'default_employee_line_id': self.employee_line_id.id,
                'default_code': self.code,
            },
        }

    def mark_resolved(self):
        if not self.env.context.get('htor_review_decision'):
            raise UserError(_(
                'Review exceptions can only be resolved through the Exception '
                'Review wizard with an explicit decision and reason.'
            ))
        self.write({
            'resolved': True,
            'resolved_by': self.env.uid,
            'resolved_at': fields.Datetime.now(),
        })

    def _htor_record_review_decision(self, decision, reason, status=None):
        """Persist auditable reviewer decision. Does not change correction amounts."""
        self.ensure_one()
        status = status or {
            'confirm_source': 'confirmed_source',
            'reject_source': 'rejected_source',
            'request_recalc': 'recalc_requested',
        }.get(decision, 'resolved_other')
        self.write({
            'review_decision': decision,
            'review_decision_reason': (reason or '').strip(),
            'review_decision_by': self.env.uid,
            'review_decision_at': fields.Datetime.now(),
            'review_status': status,
        })
        line = self.employee_line_id
        if line:
            self.env['htor.override'].with_context(htor_skip_run_invalidate=True).create({
                'run_id': self.run_id.id,
                'employee_line_id': line.id,
                'field_name': 'review_decision:%s' % self.code,
                'original_value': json.dumps({
                    'previous': self.previous_value,
                    'current': self.current_value,
                    'difference': self.difference_value,
                    'affected_period': self.affected_period,
                    'status': 'pending',
                }, sort_keys=True),
                'new_value': json.dumps({
                    'decision': decision,
                    'status': status,
                    'exception_id': self.id,
                    'code': self.code,
                }, sort_keys=True),
                'reason': (reason or '').strip(),
                'user_id': self.env.uid,
                'override_date': fields.Datetime.now(),
            })

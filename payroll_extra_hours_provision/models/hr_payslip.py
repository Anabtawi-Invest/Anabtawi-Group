# -*- coding: utf-8 -*-
import logging

from odoo import fields, models, _
from odoo.exceptions import UserError

from odoo.addons.payroll_fix_recon.models import pfr_utils as U

_logger = logging.getLogger(__name__)


class HrPayslip(models.Model):
    _inherit = 'hr.payslip'

    peh_currency_id = fields.Many2one(
        'res.currency', related='company_id.currency_id', readonly=True)
    extra_hours_provision_amount = fields.Monetary(
        string="Extra Hours Provision Liability", currency_field='peh_currency_id',
        copy=False, readonly=True,
        help="Monetary value of remaining Extra Hours after reconciliation "
             "(remaining hours x 1.25 x wage/240).")
    extra_hours_provision_delta = fields.Monetary(
        string="Extra Hours Provision Delta", currency_field='peh_currency_id',
        copy=False, readonly=True,
        help="Change vs previously provisioned liability. Drives the monthly journal entry.")
    extra_hours_provision_move_id = fields.Many2one(
        'account.move', string="Extra Hours Provision Journal", copy=False, readonly=True)
    extra_hours_provision_log_id = fields.Many2one(
        'pfr.extra.hours.provision', string="Extra Hours Provision Log",
        copy=False, readonly=True)

    # ------------------------------------------------------------------
    # Lifecycle hooks (after payroll_fix_recon sync / revert)
    # ------------------------------------------------------------------
    def _pfr_sync_settlements(self):
        res = super()._pfr_sync_settlements()
        self._peh_sync_extra_hours_provision()
        return res

    def _pfr_revert_settlements(self):
        self._peh_revert_extra_hours_provision()
        return super()._pfr_revert_settlements()

    # ------------------------------------------------------------------
    # Amount helpers
    # ------------------------------------------------------------------
    def _peh_extra_hours_liability(self):
        """Current Extra Hours bank as money (same rate as CLEAR_EXTRA / TERM_EXTRA)."""
        self.ensure_one()
        hours = max(0.0, round(self.remaining_extra_hours_balance or 0.0, 2))
        wage = self._pfr_wage() if hasattr(self, '_pfr_wage') else (
            (self.version_id.wage if getattr(self, 'version_id', False) else 0.0)
            or self.employee_id.wage or 0.0)
        return round(hours * U.OT_RATE * (wage / U.HOURLY_DIVISOR), 3)

    def _peh_prior_provision_amount(self):
        """Last confirmed Extra Hours provision liability for this employee before this slip."""
        self.ensure_one()
        Log = self.env['pfr.extra.hours.provision'].sudo()
        candidates = Log.search([
            ('employee_id', '=', self.employee_id.id),
            ('company_id', '=', self.company_id.id),
            ('state', 'in', ('draft', 'posted')),
            ('id', '!=', self.extra_hours_provision_log_id.id or 0),
        ], order='date desc, id desc', limit=20)
        for log in candidates:
            slip_date = log.payslip_id.date_to if log.payslip_id else log.date
            if slip_date and self.date_to and slip_date < self.date_to:
                return log.provision_amount or 0.0
            if log.payslip_id and log.payslip_id.id == self.id:
                continue

        prior_slip = self.search([
            ('employee_id', '=', self.employee_id.id),
            ('company_id', '=', self.company_id.id),
            ('state', '=', 'done'),
            ('id', '!=', self.id),
            ('date_to', '<', self.date_to),
        ], order='date_to desc, id desc', limit=1)
        return prior_slip.extra_hours_provision_amount or 0.0 if prior_slip else 0.0

    def _peh_accounts_ready(self, company):
        return bool(
            company.pfr_ot_provision_journal_id
            and company.pfr_ot_expense_account_id
            and company.pfr_ot_provision_account_id
        )

    def _peh_period_label(self):
        self.ensure_one()
        d = self.date_to or self.date_from
        return d.strftime('%Y-%m') if d else ''

    # ------------------------------------------------------------------
    # Sync on confirm
    # ------------------------------------------------------------------
    def _peh_sync_extra_hours_provision(self):
        for slip in self:
            if not slip.employee_id or not slip.date_to:
                continue
            if slip.extra_hours_provision_log_id and slip.extra_hours_provision_log_id.state != 'reversed':
                continue  # already provisioned for this confirm cycle

            currency = slip.company_id.currency_id
            liability = currency.round(slip._peh_extra_hours_liability())
            prior = currency.round(slip._peh_prior_provision_amount())
            delta = currency.round(liability - prior)

            slip._pfr_set({
                'extra_hours_provision_amount': liability,
                'extra_hours_provision_delta': delta,
            })

            if currency.is_zero(delta):
                continue

            company = slip.company_id
            if not slip._peh_accounts_ready(company):
                _logger.warning(
                    "[payroll_extra_hours_provision] skip JE for payslip %s (%s): "
                    "configure Extra Hours Provision journal/accounts in Payroll Settings.",
                    slip.id, slip.employee_id.name)
                continue

            try:
                move = slip._peh_create_provision_move(delta)
            except Exception:
                _logger.exception(
                    "[payroll_extra_hours_provision] failed to create provision JE for payslip %s",
                    slip.id)
                continue

            log = self.env['pfr.extra.hours.provision'].sudo().create({
                'employee_id': slip.employee_id.id,
                'company_id': company.id,
                'payslip_id': slip.id,
                'date': slip.date_to,
                'period_label': slip._peh_period_label(),
                'remaining_hours': round(slip.remaining_extra_hours_balance or 0.0, 2),
                'provision_amount': liability,
                'delta_amount': delta,
                'move_id': move.id,
                'state': 'posted' if move.state == 'posted' else 'draft',
                'note': _("Accrual from payslip confirm"),
            })
            slip._pfr_set({
                'extra_hours_provision_move_id': move.id,
                'extra_hours_provision_log_id': log.id,
            })

    def _peh_create_provision_move(self, delta):
        """Create Dr Expense / Cr Provision (or inverted when delta is negative)."""
        self.ensure_one()
        company = self.company_id
        currency = company.currency_id
        amount = currency.round(abs(delta))
        if currency.is_zero(amount):
            raise UserError(_("Extra Hours provision delta is zero."))

        journal = company.pfr_ot_provision_journal_id
        expense = company.pfr_ot_expense_account_id
        provision = company.pfr_ot_provision_account_id
        partner = self.employee_id.sudo().work_contact_id
        label = _("Extra Hours Provision: %s - %s") % (self._peh_period_label(), self.employee_id.name)

        if delta > 0:
            # Accrue: Dr OT Expense / Cr OT Provision
            debit_account, credit_account = expense, provision
        else:
            # Consume / reverse: Dr OT Provision / Cr OT Expense
            debit_account, credit_account = provision, expense

        move = self.env['account.move'].sudo().create({
            'move_type': 'entry',
            'date': self.date_to,
            'journal_id': journal.id,
            'company_id': company.id,
            'ref': label,
            'line_ids': [
                (0, 0, {
                    'name': label,
                    'account_id': debit_account.id,
                    'partner_id': partner.id if partner else False,
                    'debit': amount,
                    'credit': 0.0,
                }),
                (0, 0, {
                    'name': label,
                    'account_id': credit_account.id,
                    'partner_id': partner.id if partner else False,
                    'debit': 0.0,
                    'credit': amount,
                }),
            ],
        })
        if company.pfr_ot_provision_auto_post:
            move.action_post()
        return move

    # ------------------------------------------------------------------
    # Revert on cancel / draft / unlink
    # ------------------------------------------------------------------
    def _peh_revert_extra_hours_provision(self):
        for slip in self:
            log = slip.extra_hours_provision_log_id.sudo()
            move = slip.extra_hours_provision_move_id.sudo() or (log.move_id if log else False)
            if not move and not log:
                slip._pfr_set({
                    'extra_hours_provision_amount': 0.0,
                    'extra_hours_provision_delta': 0.0,
                })
                continue

            reversal = False
            if move:
                if move.state == 'draft':
                    try:
                        if hasattr(move, 'button_cancel'):
                            move.button_cancel()
                        elif hasattr(move, 'action_cancel'):
                            move.action_cancel()
                    except Exception:
                        _logger.exception(
                            "[payroll_extra_hours_provision] could not cancel draft move %s", move.id)
                    try:
                        move.with_context(force_delete=True).unlink()
                    except Exception:
                        _logger.exception(
                            "[payroll_extra_hours_provision] could not delete draft move %s", move.id)
                    move = False
                    if log and log.exists():
                        log.write({
                            'move_id': False,
                            'state': 'cancelled',
                            'note': _("Cancelled because payslip was cancelled / reset"),
                        })
                elif move.state == 'posted':
                    reversal = slip._peh_reverse_move(move)
                    if log and log.exists():
                        log.write({
                            'reversal_move_id': reversal.id if reversal else False,
                            'state': 'reversed',
                            'note': _("Reversed because payslip was cancelled / reset"),
                        })
                elif move.state == 'cancel':
                    if log and log.exists() and log.state != 'reversed':
                        log.write({'state': 'cancelled'})

            if log and log.exists() and log.state not in ('reversed', 'cancelled'):
                log.write({'state': 'cancelled' if not reversal else 'reversed'})

            slip._pfr_set({
                'extra_hours_provision_amount': 0.0,
                'extra_hours_provision_delta': 0.0,
                'extra_hours_provision_move_id': False,
                'extra_hours_provision_log_id': False,
            })

    def _peh_reverse_move(self, move):
        self.ensure_one()
        if not move or move.state != 'posted':
            return False
        # Prefer native reverse when available
        try:
            reverse_moves = move._reverse_moves(default_values_list=[{
                'date': fields.Date.context_today(self),
                'ref': _("Reversal of %s") % (move.name or move.ref or move.id),
            }], cancel=True)
            if reverse_moves:
                return reverse_moves[0]
        except Exception:
            _logger.exception(
                "[payroll_extra_hours_provision] native reverse failed for move %s; creating manual reversal",
                move.id)

        line_vals = []
        for line in move.line_ids.filtered(lambda l: not l.display_type):
            line_vals.append((0, 0, {
                'name': _("Reversal: %s") % (line.name or ''),
                'account_id': line.account_id.id,
                'partner_id': line.partner_id.id if line.partner_id else False,
                'debit': line.credit,
                'credit': line.debit,
            }))
        if not line_vals:
            return False
        rev = self.env['account.move'].sudo().create({
            'move_type': 'entry',
            'date': fields.Date.context_today(self),
            'journal_id': move.journal_id.id,
            'company_id': move.company_id.id,
            'ref': _("Reversal of %s") % (move.name or move.ref or move.id),
            'line_ids': line_vals,
        })
        if self.company_id.pfr_ot_provision_auto_post:
            rev.action_post()
        return rev

    def action_open_extra_hours_provision_move(self):
        self.ensure_one()
        move = self.extra_hours_provision_move_id
        if not move and self.extra_hours_provision_log_id:
            move = self.extra_hours_provision_log_id.move_id
        if not move:
            raise UserError(_("No Extra Hours provision journal entry on this payslip."))
        return {
            'type': 'ir.actions.act_window',
            'name': _("Extra Hours Provision"),
            'res_model': 'account.move',
            'res_id': move.id,
            'view_mode': 'form',
            'target': 'current',
        }

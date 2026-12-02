# -*- coding: utf-8 -*-
from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    pfr_ot_provision_journal_id = fields.Many2one(
        'account.journal', string="Extra Hours Provision Journal",
        check_company=True,
        domain="[('type', '=', 'general')]",
        help="General journal used for monthly Extra Hours OT provision entries.")
    pfr_ot_expense_account_id = fields.Many2one(
        'account.account', string="Extra Hours OT Expense Account",
        check_company=True,
        help="Debited when Extra Hours liability increases (monthly accrual).")
    pfr_ot_provision_account_id = fields.Many2one(
        'account.account', string="Extra Hours OT Provision Account",
        check_company=True,
        help="Credited for Extra Hours liability. Debited on termination settlement (TERM_EXTRA).")
    pfr_ot_provision_auto_post = fields.Boolean(
        string="Auto-Post Extra Hours Provision Entries",
        default=True,
        help="When enabled, monthly Extra Hours provision journal entries are posted on payslip confirm.")


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    pfr_ot_provision_journal_id = fields.Many2one(
        related='company_id.pfr_ot_provision_journal_id', readonly=False)
    pfr_ot_expense_account_id = fields.Many2one(
        related='company_id.pfr_ot_expense_account_id', readonly=False)
    pfr_ot_provision_account_id = fields.Many2one(
        related='company_id.pfr_ot_provision_account_id', readonly=False)
    pfr_ot_provision_auto_post = fields.Boolean(
        related='company_id.pfr_ot_provision_auto_post', readonly=False)

    def set_values(self):
        res = super().set_values()
        for wizard in self:
            company = wizard.company_id
            if company.pfr_ot_provision_account_id:
                self.env['hr.salary.rule'].sudo()._peh_sync_term_extra_debit(
                    company.pfr_ot_provision_account_id)
        return res

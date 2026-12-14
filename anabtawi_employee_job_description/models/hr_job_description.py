# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class HrJobDescription(models.Model):
    _name = 'hr.job.description'
    _description = 'Job Description'
    _order = 'job_id, name, id'
    _rec_name = 'name'

    name = fields.Char(string='Job Description', required=True, translate=True)
    job_id = fields.Many2one(
        'hr.job',
        string='Job Position',
        required=True,
        ondelete='cascade',
        index=True,
        check_company=True,
    )
    company_id = fields.Many2one(
        related='job_id.company_id',
        store=True,
        readonly=True,
    )
    description = fields.Html(string='Description', sanitize_attributes=False)
    active = fields.Boolean(default=True)

    _job_id_uniq = models.Constraint(
        'unique(job_id)',
        'Each job position can have only one job description.',
    )

    @api.onchange('job_id')
    def _onchange_job_id(self):
        if self.job_id and (not self.name or self.name == self._origin.job_id.name):
            self.name = self.job_id.name

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('name') and vals.get('job_id'):
                job = self.env['hr.job'].browse(vals['job_id'])
                vals['name'] = job.name
        return super().create(vals_list)

    def write(self, vals):
        if vals.get('job_id') and not vals.get('name'):
            job = self.env['hr.job'].browse(vals['job_id'])
            vals = dict(vals, name=job.name)
        return super().write(vals)

    @api.constrains('job_id')
    def _check_job_id(self):
        for rec in self:
            if not rec.job_id:
                raise ValidationError(_('A job description must be linked to a job position.'))

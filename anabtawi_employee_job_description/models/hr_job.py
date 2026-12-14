# -*- coding: utf-8 -*-
from odoo import api, fields, models


class HrJob(models.Model):
    _inherit = 'hr.job'

    job_description_id = fields.Many2one(
        'hr.job.description',
        string='Job Description',
        compute='_compute_job_description_id',
    )

    def _compute_job_description_id(self):
        descriptions = self.env['hr.job.description'].sudo().with_context(active_test=False).search([
            ('job_id', 'in', self.ids),
        ])
        mapping = {desc.job_id.id: desc for desc in descriptions}
        for job in self:
            job.job_description_id = mapping.get(job.id, False)

    def _ensure_job_description(self):
        Description = self.env['hr.job.description'].sudo().with_context(active_test=False)
        existing_job_ids = set(Description.search([('job_id', 'in', self.ids)]).mapped('job_id').ids)
        vals_list = [
            {
                'job_id': job.id,
                'name': job.name,
            }
            for job in self
            if job.id not in existing_job_ids
        ]
        if vals_list:
            Description.create(vals_list)
        return True

    @api.model_create_multi
    def create(self, vals_list):
        jobs = super().create(vals_list)
        jobs._ensure_job_description()
        return jobs

    def write(self, vals):
        res = super().write(vals)
        if 'name' in vals:
            descriptions = self.env['hr.job.description'].sudo().with_context(active_test=False).search([
                ('job_id', 'in', self.ids),
            ])
            for description in descriptions:
                description.name = description.job_id.name
        self._ensure_job_description()
        return res

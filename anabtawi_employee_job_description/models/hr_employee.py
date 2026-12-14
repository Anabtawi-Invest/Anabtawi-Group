# -*- coding: utf-8 -*-
from odoo import api, fields, models


class HrEmployee(models.Model):
    _inherit = 'hr.employee'

    job_position_copy_id = fields.Many2one(
        'hr.job',
        string='Job Position Copy',
        related='job_id',
        readonly=True,
    )
    job_description_id = fields.Many2one(
        'hr.job.description',
        string='Job Description',
        compute='_compute_job_description_id',
        readonly=True,
    )

    @api.depends('job_id', 'job_position_copy_id')
    def _compute_job_description_id(self):
        jobs = self.mapped('job_position_copy_id')
        descriptions = self.env['hr.job.description'].sudo().with_context(active_test=False).search([
            ('job_id', 'in', jobs.ids),
        ])
        mapping = {desc.job_id.id: desc.id for desc in descriptions}
        for employee in self:
            employee.job_description_id = mapping.get(employee.job_position_copy_id.id, False)

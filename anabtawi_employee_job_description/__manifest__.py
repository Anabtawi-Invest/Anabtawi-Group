# -*- coding: utf-8 -*-
{
    'name': 'Anabtawi Employee Job Description',
    'version': '19.0.1.0.0',
    'category': 'Human Resources',
    'summary': 'Link each job position to a job description that employees can open from their form',
    'author': 'Anabtawi Group',
    'license': 'LGPL-3',
    'depends': ['hr'],
    'data': [
        'security/ir.model.access.csv',
        'views/hr_job_description_views.xml',
        'views/hr_employee_views.xml',
        'views/menus.xml',
    ],
    'post_init_hook': 'post_init_hook',
    'installable': True,
    'application': False,
}

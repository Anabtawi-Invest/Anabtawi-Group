# -*- coding: utf-8 -*-
{
    'name': 'HR Enhancement',
    'version': '1.2',
    'category': 'Human Resources',
    'summary': 'Accrual plan milestone from contract start and other HR enhancements',
    "author":"Anabtawi",
    'description': """
        Adds options to base leave accrual plan milestones on:
        - allocation start date
        - this employee's contract start date
        - earliest contract start across companies for the same name + employee number
          (ended contracts included; accrual credits still start from the allocation date)
    """,
    'depends': ['hr_holidays', 'hr', 'hr_employee_code'],
    'data': [
        'views/hr_leave_accrual_views.xml',
        'views/hr_leave_allocation_views.xml',
    ],
    'installable': True,
    'license': 'LGPL-3',
}

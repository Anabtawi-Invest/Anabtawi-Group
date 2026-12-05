{
    'name': 'Attendances: Show All Active Employees',
    'version': '19.0.1.0.6',
    'category': 'Human Resources/Attendances',
    'summary': 'Show all active company employees on Attendances Overview '
               'list and Gantt, including those with zero check-ins.',
    'author': 'Anabtawi Group',
    'license': 'LGPL-3',
    'depends': ['hr_attendance'],
    'data': [
        'views/hr_attendance_views.xml',
    ],
    'installable': True,
    'application': False,
}

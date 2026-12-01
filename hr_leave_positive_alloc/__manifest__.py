# -*- coding: utf-8 -*-
{
    'name': 'HR Leave Positive Allocation Consume',
    'version': '19.0.1.0.0',
    'category': 'Human Resources/Time Off',
    'summary': 'Consume time off from positive allocations only; keep negative recon lines as balance adjustments',
    'description': """
Payroll recon posts validated negative leave allocations (e.g. Paid Time Off -1.21).
Standard Odoo still tries to consume requests from those lines, which breaks leave
validation even when the net balance is positive.

This module:
- consumes time off only from allocations with a positive number of days
- still counts negative allocations in the net remaining balance
- blocks requests that would push net remaining below the allowed negative cap
    """,
    'author': 'Anabtawi Group',
    'license': 'LGPL-3',
    'depends': [
        'hr_holidays',
    ],
    'data': [],
    'installable': True,
    'application': False,
    'auto_install': False,
}

{
    "name": "Anabtawi Deferred Expenses (Odoo 15-style)",
    "version": "19.0.2.0.0",
    "category": "Accounting/Accounting",
    "summary": "Odoo 15-style deferred expenses: prepaid-first bills, models, Expense Board, account automation",
    "author": "Anabtawi Group",
    "license": "LGPL-3",
    "depends": [
        "account_accountant",
        "analytic",
        "product",
    ],
    "data": [
        "security/ir.model.access.csv",
        "views/deferred_expense_model_views.xml",
        "views/deferred_expense_views.xml",
        "views/product_views.xml",
        "views/account_account_views.xml",
        "views/account_move_views.xml",
        "wizard/deferred_expense_modify_wizard_views.xml",
    ],
    "installable": True,
    "application": False,
}

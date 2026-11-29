{
    "name": "Project Budget Control",
    "version": "19.0.2.0.0",
    "category": "Construction",
    "summary": "Simple project budget, RFQ, vendor offer and PO control with approvals",
    "description": """
Construction Project Control
============================

A simple, standalone control flow for construction projects. It does NOT
create accounting entries or Odoo Purchase Orders - it only tracks budgets
and approvals.

Flow
----
1. Project: define the budget by category (Design, Construction, Interior
   Design, Interior Work, Furniture, ...) and submit it for approval.
2. RFQ: for an approved project, create an RFQ against one budget line,
   invite vendors and record their offers.
3. Offer selection: choose the winning offer and submit it for approval.
   Blocked if it exceeds the budget line's remaining amount.
4. PO: created automatically from the approved offer, then approved on its
   own. After approval it can be marked Received and Paid.

Approval chain (same for budget, offer selection and PO)
--------------------------------------------------------
Accounting -> General Manager (at/above GM threshold)
-> Chairman (at/above Chairman threshold). Thresholds are set in Settings.
""",
    "author": "Custom Development",
    "license": "LGPL-3",
    "depends": ["mail", "base"],
    "external_dependencies": {"python": ["xlsxwriter"]},
    "data": [
        "security/construction_security.xml",
        "security/ir.model.access.csv",
        "data/construction_data.xml",
        "wizard/construction_reject_wizard_views.xml",
        "views/construction_vendor_views.xml",
        "views/construction_company_views.xml",
        "views/construction_budget_category_views.xml",
        "views/construction_project_views.xml",
        "views/construction_rfq_views.xml",
        "views/construction_po_views.xml",
        "views/construction_payment_request_views.xml",
        "views/res_config_settings_views.xml",
        "views/construction_menus.xml",
        "report/construction_rfq_report.xml",
        "report/construction_po_report.xml",
    ],
    "installable": True,
    "application": True,
}

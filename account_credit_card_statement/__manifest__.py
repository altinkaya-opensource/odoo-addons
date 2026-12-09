# Copyright 2026 Ahmet Yiğit Budak (https://github.com/yibudak)
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
{
    "name": "Credit Card Statements",
    "version": "16.0.1.1.0",
    "category": "Accounting/Accounting",
    "summary": "Keep credit card statements with their PDF and lines, and "
    "create the supplier payments of the lines",
    "author": "Altinkaya Enclosures, Ahmet Yiğit Budak",
    "website": "https://github.com/altinkaya-opensource/odoo-addons",
    "license": "AGPL-3",
    "depends": ["account"],
    "data": [
        "security/ir.model.access.csv",
        "security/account_credit_card_statement_security.xml",
        "views/account_credit_card_statement_views.xml",
    ],
    "installable": True,
    "application": False,
}

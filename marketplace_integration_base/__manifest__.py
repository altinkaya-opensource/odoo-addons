# Copyright 2026 Ahmet Yigit Budak (https://github.com/yibudak)
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

{
    "name": "Marketplace Integration Base",
    "version": "16.0.1.1.3",
    "category": "Sales/Sales",
    "summary": "Shared helpers for marketplace integration modules",
    "author": "Ahmet Yigit Budak, Altinkaya Enclosures",
    "website": "https://github.com/altinkaya-opensource/odoo-addons",
    "license": "LGPL-3",
    "depends": [
        "base",
        "product",
        "sale",
        "stock",
        "account",
        "stock_picking_invoice_link",
        "altinkaya_sales",
        "delivery",
        "delivery_state",
        "queue_job",
        "l10n_tr_account_einvoice_base",
    ],
    "data": ["security/security.xml", "views/menus.xml"],
    "installable": True,
    "application": False,
}

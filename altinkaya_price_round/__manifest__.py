# Copyright 2023 Yiğit Budak (https://github.com/yibudak)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl)
{
    "name": "Altinkaya Price Round",
    "summary": "Round prices to 2 decimal places",
    "version": "16.0.1.0.1",
    "author": "Yiğit Budak, Altinkaya Enclosures",
    "website": "https://github.com/altinkaya-opensource/odoo-addons",
    "license": "LGPL-3",
    "category": "Tools",
    "depends": ["base", "sale", "account"],
    "data": [],
    "assets": {
        "web.assets_backend": [
            "altinkaya_price_round/static/src/js/tax_totals.js",
        ],
    },
    "installable": True,
}

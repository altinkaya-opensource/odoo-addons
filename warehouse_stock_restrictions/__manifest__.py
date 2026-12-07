# Copyright 2025 Erol Develi (https://github.com/erlinberg)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
{
    "name": "Warehouse Restrictions",
    "summary": """Warehouse and Stock Location Restriction on Users.""",
    "author": "Erol Develi, Altinkaya Enclosures",
    "website": "https://github.com/altinkaya-opensource/odoo-addons",
    "license": "AGPL-3",
    "category": "Warehouse",
    "version": "16.0.0.1.0",
    "depends": ["base", "stock", "sale_management"],
    "data": [
        "security/warehouse_stock_restrictions_groups.xml",
        "security/ir.model.access.csv",
        "views/res_users_views.xml",
        "views/stock_quant_views.xml",
        # "data/ir_rule.xml",
    ],
}

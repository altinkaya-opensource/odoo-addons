# Copyright 2026 Altinkaya Enclosures
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo import fields, models


class IrUiMenu(models.Model):
    _inherit = "ir.ui.menu"

    count_records = fields.Boolean(
        string="Show Record Count",
        help="Show the number of records visible with the list's default filters.",
    )

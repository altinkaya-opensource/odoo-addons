# Copyright 2026 Altinkaya Enclosures
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo import api, fields, models


class IrUiMenu(models.Model):
    _inherit = "ir.ui.menu"

    count_records = fields.Boolean(
        string="Show Record Count",
        help="Count matching records or sum the enabled submenus.",
    )
    count_domain = fields.Char(
        help="Override the list filters for this badge only. Leave empty or use [] "
        "to count the default list results.",
    )
    count_model = fields.Char(
        compute="_compute_count_model", groups="base.group_system"
    )

    @api.depends("action", "child_id")
    def _compute_count_model(self):
        """Provide the domain editor with the model of a leaf menu's action."""
        for menu in self:
            action = menu.action
            menu.count_model = False
            if not action or menu.child_id:
                continue
            if action._name in ("ir.actions.act_window", "ir.actions.client"):
                menu.count_model = action.res_model
            elif action._name == "ir.actions.server":
                menu.count_model = action.model_name

# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools import float_compare, float_round
from odoo.tools.misc import formatLang


class StockMove(models.Model):
    _inherit = "stock.move"

    apply_expected_consumption = fields.Boolean(
        compute="_compute_apply_expected_consumption"
    )

    def _compute_apply_expected_consumption(self):
        self.apply_expected_consumption = False

    def _expected_consumption_quantities(self):
        """Allocate this batch's expected consumption to existing detail rows."""
        self.ensure_one()
        if (
            not self.raw_material_production_id
            or self.scrapped
            or self.state in ("draft", "done", "cancel")
        ):
            raise UserError(_("Only open manufacturing components can be filled."))

        unit = self.product_uom
        expected = (self._origin or self).should_consume_qty
        if float_compare(expected, 0, precision_rounding=unit.rounding) <= 0:
            raise UserError(_("Enter the producing quantity on the order first."))

        lines = self.move_line_ids.sorted(lambda line: line._origin.id or 0)
        if not lines:
            raise UserError(
                _("Add and save a detail line or reserve the material first.")
            )

        tracked = self.has_tracking != "none"
        digits = self.env["decimal.precision"].precision_get("Product Unit of Measure")
        if not tracked and len(lines) == 1:
            quantity = unit._compute_quantity(
                expected, lines.product_uom_id, rounding_method="HALF-UP"
            )
            converted = lines.product_uom_id._compute_quantity(
                quantity, unit, round=False
            )
            if not float_compare(converted, expected, precision_rounding=unit.rounding):
                return [(lines, round(quantity, digits))]

        remaining = expected
        quantities = []
        for line in lines:
            quantity = 0.0
            original = line._origin
            has_reserved_lot = (
                line.lot_id
                and line.lot_id == original.lot_id
                and line.location_id == original.location_id
                and line.product_uom_id == original.product_uom_id
            )
            if (not tracked or has_reserved_lot) and remaining > 0:
                line_unit = line.product_uom_id
                needed = unit._compute_quantity(remaining, line_unit, round=False)
                quantity = float_round(
                    min(needed, line.reserved_uom_qty),
                    precision_rounding=line_unit.rounding,
                    rounding_method="DOWN",
                )
                quantity = round(quantity, digits)
                remaining -= line_unit._compute_quantity(quantity, unit, round=False)
            quantities.append((line, quantity))

        if float_compare(remaining, 0, precision_rounding=unit.rounding) > 0:
            raise UserError(
                _("The existing detail lines are short by %(quantity)s %(unit)s.")
                % {
                    "quantity": formatLang(
                        self.env, remaining, dp="Product Unit of Measure"
                    ),
                    "unit": unit.display_name,
                }
            )
        return quantities

    @api.onchange("apply_expected_consumption")
    def _onchange_apply_expected_consumption(self):
        if not self.apply_expected_consumption:
            return
        self.apply_expected_consumption = False
        try:
            quantities = self._expected_consumption_quantities()
        except UserError as error:
            return {
                "warning": {
                    "title": _("Use Expected Quantity"),
                    "message": error.args[0],
                }
            }
        for line, quantity in quantities:
            line.qty_done = quantity

    def preview_expected_consumption(self):
        """Return the same draft quantities to the mobile detail editor."""
        self.ensure_one()
        self.check_access_rights("write")
        self.check_access_rule("write")
        self.move_line_ids.check_access_rights("write")
        self.move_line_ids.check_access_rule("write")
        return {
            line.id: quantity
            for line, quantity in self._expected_consumption_quantities()
        }

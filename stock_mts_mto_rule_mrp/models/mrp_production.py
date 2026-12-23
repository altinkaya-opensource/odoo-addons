# Copyright 2026 Ahmet Yiğit Budak (https://github.com/yibudak)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from collections import defaultdict

from odoo import models
from odoo.tools import float_compare, float_round


class MrpProduction(models.Model):
    _inherit = "mrp.production"

    def _update_raw_moves(self, factor):
        """Round the moves of a split component up together.

        Core rounds every move up on its own, so the halves of an MTS/MTO
        split could add up to more than the order needs."""
        needed_qties = [
            (moves, sum(moves.mapped("product_uom_qty")) * factor)
            for moves in self._get_split_raw_moves()
        ]
        update_info = super()._update_raw_moves(factor)
        moves_to_assign = self.env["stock.move"]
        for moves, needed_qty in needed_qties:
            moves_to_assign |= self._remove_split_excess(moves, needed_qty)
        moves_to_assign._action_assign()
        return [
            (move, old_qty, move.product_uom_qty)
            for move, old_qty, _new_qty in update_info
        ]

    def _get_split_raw_moves(self):
        """Return the open moves of each component that has several of them."""
        self.ensure_one()
        moves_by_component = defaultdict(lambda: self.env["stock.move"])
        for move in self.move_raw_ids:
            if move.state not in ("done", "cancel"):
                key = (move.bom_line_id, move.product_id, move.product_uom)
                moves_by_component[key] |= move
        return [moves for moves in moves_by_component.values() if len(moves) > 1]

    def _remove_split_excess(self, moves, needed_qty):
        """Lower ``moves`` of one component to ``needed_qty`` rounded up.

        The MTS moves are lowered first: what the MTO moves ask for is already
        procured. Return the lowered moves that had a reservation."""
        rounding = moves.product_uom.rounding
        excess = sum(moves.mapped("product_uom_qty")) - float_round(
            needed_qty, precision_rounding=rounding, rounding_method="UP"
        )
        reserved_moves = self.env["stock.move"]
        for move in moves.sorted(lambda m: m.procure_method != "make_to_stock"):
            if float_compare(excess, 0.0, precision_rounding=rounding) <= 0:
                break
            removed_qty = min(excess, move.product_uom_qty)
            if move.reserved_availability:
                reserved_moves |= move
            move.product_uom_qty = float_round(
                move.product_uom_qty - removed_qty, precision_rounding=rounding
            )
            excess -= removed_qty
        return reserved_moves

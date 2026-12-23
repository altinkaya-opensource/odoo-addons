# Copyright 2026 Ahmet Yiğit Budak (https://github.com/yibudak)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from collections import defaultdict

from odoo import models
from odoo.tools import float_compare, float_round


class MrpProduction(models.Model):
    _inherit = "mrp.production"

    def _update_raw_moves(self, factor):
        """Round the two halves of an MTS/MTO split up together.

        Core rounds every move up on its own, so the halves could add up to
        more than the order needs. Only the MTS half gives the excess back:
        core procures the change of the MTO half in the same call."""
        needed_qties = [
            (
                mts_move,
                mto_move,
                (mts_move.product_uom_qty + mto_move.product_uom_qty) * factor,
            )
            for mts_move, mto_move in self._get_split_raw_move_pairs()
        ]
        update_info = super()._update_raw_moves(factor)
        moves_to_assign = self.env["stock.move"]
        for mts_move, mto_move, needed_qty in needed_qties:
            rounding = mts_move.product_uom.rounding
            excess = (
                mts_move.product_uom_qty
                + mto_move.product_uom_qty
                - float_round(
                    needed_qty, precision_rounding=rounding, rounding_method="UP"
                )
            )
            if float_compare(excess, 0.0, precision_rounding=rounding) <= 0:
                continue
            if mts_move.reserved_availability:
                moves_to_assign |= mts_move
            mts_move.product_uom_qty = float_round(
                mts_move.product_uom_qty - excess, precision_rounding=rounding
            )
        moves_to_assign._action_assign()
        return [
            (move, old_qty, move.product_uom_qty)
            for move, old_qty, _new_qty in update_info
        ]

    def _get_split_raw_move_pairs(self):
        """Return the (MTS move, MTO move) of each component split in two.

        Any other set of open moves of one component is not such a split, for
        example two MTO moves that were each procured on their own."""
        self.ensure_one()
        moves_by_component = defaultdict(lambda: self.env["stock.move"])
        for move in self.move_raw_ids:
            if move.state not in ("done", "cancel"):
                key = (move.bom_line_id, move.product_id, move.product_uom)
                moves_by_component[key] |= move
        pairs = []
        for moves in moves_by_component.values():
            mts_moves = moves.filtered(lambda m: m.procure_method == "make_to_stock")
            mto_moves = moves - mts_moves
            if len(mts_moves) == 1 and len(mto_moves) == 1:
                pairs.append((mts_moves, mto_moves))
        return pairs

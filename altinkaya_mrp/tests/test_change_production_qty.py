from odoo import Command
from odoo.tests.common import TransactionCase, tagged


# Real DB records need the full registry (altinkaya_stock removal strategy).
@tagged("post_install", "-at_install")
class TestChangeProductionQty(TransactionCase):
    """The core wizard resets qty_producing to the new total; our override
    must keep a deliberately partial qty_producing untouched."""

    def _find_production(self):
        # Reuse an existing MO instead of building product + BOM + MO from
        # scratch: record creation trips altinkaya_stock's custom create
        # stack, which is unrelated to this feature.
        return self.env["mrp.production"].search(
            [
                ("state", "=", "confirmed"),
                ("workorder_ids", "=", False),
                ("product_qty", ">=", 20),
                ("product_id.tracking", "=", "none"),
            ],
            limit=1,
        )

    def _change_qty(self, production, new_qty):
        wizard = self.env["change.production.qty"].create(
            {"mo_id": production.id, "product_qty": new_qty}
        )
        wizard.change_prod_qty()

    def test_partial_qty_producing_preserved(self):
        production = self._find_production()
        if not production:
            self.skipTest("no suitable manufacturing order in this DB")
        partial_qty = round(production.product_qty / 2)
        production.qty_producing = partial_qty
        # Stay within the 5% tolerance of _check_change_permitted.
        new_qty = production.product_qty + production.product_qty // 20
        self._change_qty(production, new_qty)
        self.assertEqual(production.product_qty, new_qty)
        self.assertEqual(production.qty_producing, partial_qty)

    def test_full_qty_producing_follows_total(self):
        production = self._find_production()
        if not production:
            self.skipTest("no suitable manufacturing order in this DB")
        production.qty_producing = production.product_qty
        new_qty = production.product_qty + production.product_qty // 20
        self._change_qty(production, new_qty)
        self.assertEqual(production.qty_producing, new_qty)


@tagged("post_install", "-at_install")
class TestChangeChildProductionQty(TransactionCase):
    """Changing the quantity of a child order updates the transfers after it,
    but not the component line of the parent order: 20 sets need 40 parts,
    however many parts the child order produces."""

    def setUp(self):
        super().setUp()
        self.warehouse = self.env.ref("stock.warehouse0")
        self.stock_location = self.warehouse.lot_stock_id
        self.part = self._create_product("Part")
        self.kit = self._create_product("Set")
        raw_material = self._create_product("Raw material")
        self._create_bom(self.part, raw_material, 1)
        self._create_bom(self.kit, self.part, 2)
        self.parent = self._create_production(self.kit, 20)
        self.child = self._create_production(self.part, 40)
        self.component_move = self.parent.move_raw_ids
        self.assertEqual(self.component_move.product_uom_qty, 40)

    def _create_product(self, name):
        return self.env["product.product"].create(
            {"name": name, "type": "product", "sale_line_warn": "no-message"}
        )

    def _create_bom(self, product, component, component_qty):
        self.env["mrp.bom"].create(
            {
                "product_id": product.id,
                "product_tmpl_id": product.product_tmpl_id.id,
                "bom_line_ids": [
                    Command.create(
                        {"product_id": component.id, "product_qty": component_qty}
                    )
                ],
            }
        )

    def _create_production(self, product, qty):
        production = self.env["mrp.production"].create(
            {
                "product_id": product.id,
                "bom_id": self.env["mrp.bom"]._bom_find(product)[product].id,
                "product_qty": qty,
                "product_uom_id": product.uom_id.id,
                "picking_type_id": self.warehouse.manu_type_id.id,
                "location_src_id": self.stock_location.id,
                "location_dest_id": self.stock_location.id,
            }
        )
        production.action_confirm()
        return production

    def _link_child_to(self, move):
        """Link the child order to the move it was created for, as the
        procurement does."""
        self.child.move_finished_ids.move_dest_ids = move
        self.child.move_dest_ids = move

    def _change_child_qty(self, new_qty):
        # Stay within 5%: altinkaya_approval may hold back a larger change.
        self.env["change.production.qty"].create(
            {"mo_id": self.child.id, "product_qty": new_qty}
        ).change_prod_qty()
        self.assertEqual(self.child.product_qty, new_qty)

    def test_increase_keeps_parent_component(self):
        self._link_child_to(self.component_move)
        self._change_child_qty(42)
        self.assertEqual(self.component_move.product_uom_qty, 40)

    def test_decrease_keeps_parent_component(self):
        self._link_child_to(self.component_move)
        self._change_child_qty(38)
        self.assertEqual(self.component_move.product_uom_qty, 40)

    def test_transfer_before_parent_component_follows_child(self):
        transfer_move = self.env["stock.move"].create(
            {
                "name": self.part.name,
                "product_id": self.part.id,
                "product_uom_qty": 40,
                "location_id": self.stock_location.id,
                "location_dest_id": self.stock_location.id,
                "move_dest_ids": self.component_move.ids,
            }
        )
        self._link_child_to(transfer_move)
        self._change_child_qty(42)
        self.assertEqual(transfer_move.product_uom_qty, 42)
        self.assertEqual(self.component_move.product_uom_qty, 40)

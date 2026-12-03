# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from odoo import Command
from odoo.exceptions import UserError
from odoo.tests.common import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestExpectedConsumption(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.unit = cls.env.ref("uom.product_uom_unit")
        cls.kg = cls.env.ref("uom.product_uom_kgm")
        cls.kg.rounding = 0.001
        cls.warehouse = cls.env["stock.warehouse"].search(
            [("company_id", "=", cls.env.company.id)], limit=1
        )
        cls.finished = cls.env["product.product"].create(
            {"name": "Expected Consumption Assembly", "type": "product"}
        )
        cls.material = cls.env["product.product"].create(
            {
                "name": "Expected Consumption Resin",
                "type": "product",
                "tracking": "lot",
                "uom_id": cls.kg.id,
                "uom_po_id": cls.kg.id,
            }
        )

    def _make_move(self, *stock_quantities):
        stock = self.warehouse.lot_stock_id
        for index, quantity in enumerate(stock_quantities):
            lot = self.env["stock.lot"].create(
                {
                    "name": f"RESIN-{index}",
                    "product_id": self.material.id,
                    "company_id": self.env.company.id,
                }
            )
            self.env["stock.quant"]._update_available_quantity(
                self.material, stock, quantity, lot_id=lot
            )
        production = self.env["mrp.production"].create(
            {
                "product_id": self.finished.id,
                "product_uom_id": self.unit.id,
                "product_qty": 4,
                "picking_type_id": self.warehouse.manu_type_id.id,
                "location_src_id": stock.id,
                "location_dest_id": stock.id,
                "move_raw_ids": [
                    Command.create(
                        {
                            "name": self.material.name,
                            "product_id": self.material.id,
                            "product_uom": self.kg.id,
                            "product_uom_qty": 0.5,
                            "location_id": stock.id,
                            "location_dest_id": (
                                self.finished.property_stock_production.id
                            ),
                        }
                    )
                ],
            }
        )
        production.action_confirm()
        production.action_assign()
        production.qty_producing = 3
        return production.move_raw_ids

    def test_fractional_batch_split_and_preview_leaves_database_untouched(self):
        move = self._make_move(0.175, 0.325)
        lines = move.move_line_ids.sorted("id")
        self.assertEqual(len(lines), 2)
        reserved = lines.mapped("reserved_uom_qty")
        preview = move.preview_expected_consumption()
        self.assertEqual(sorted(preview.values()), [0.175, 0.2])
        self.assertEqual(sum(preview.values()), 0.375)
        for line in lines:
            self.assertLessEqual(preview[line.id], line.reserved_uom_qty)
        self.assertEqual(lines.mapped("qty_done"), [0.0, 0.0])
        self.assertEqual(lines.mapped("reserved_uom_qty"), reserved)

        result = move.onchange(
            {
                "move_line_ids": [Command.set(lines.ids)],
                "apply_expected_consumption": True,
            },
            ["apply_expected_consumption"],
            {
                "apply_expected_consumption": "1",
                "move_line_ids": "",
                "move_line_ids.qty_done": "",
            },
        )
        self.assertNotIn("warning", result)
        self.assertEqual(
            {
                line_id: round(values["qty_done"], 3)
                for op, line_id, values in result["value"]["move_line_ids"]
                if op == Command.UPDATE
            },
            preview,
        )
        self.assertEqual(lines.mapped("qty_done"), [0.0, 0.0])

    def test_shortage_keeps_existing_draft_and_reservation(self):
        move = self._make_move(0.175).with_context(lang="en_US")
        line = move.move_line_ids
        line.qty_done = 0.1
        with self.assertRaisesRegex(UserError, "short by"):
            move.preview_expected_consumption()
        self.assertEqual(line.qty_done, 0.1)
        self.assertEqual(line.reserved_uom_qty, 0.175)

        draft = move.new({"apply_expected_consumption": True}, origin=move)
        result = draft._onchange_apply_expected_consumption()
        self.assertIn("short by", result["warning"]["message"])
        self.assertFalse(draft.apply_expected_consumption)
        self.assertEqual(draft.move_line_ids.qty_done, 0.1)

    def test_untracked_detail_can_take_the_full_fraction_without_a_reservation(self):
        self.material.tracking = "none"
        move = self._make_move()
        line = self.env["stock.move.line"].create(
            {
                "move_id": move.id,
                "product_id": move.product_id.id,
                "location_id": move.location_id.id,
                "location_dest_id": move.location_dest_id.id,
                "product_uom_id": move.product_uom.id,
            }
        )

        self.assertEqual(move.preview_expected_consumption(), {line.id: 0.375})
        self.assertEqual(line.qty_done, 0.0)
        self.assertEqual(line.reserved_uom_qty, 0.0)

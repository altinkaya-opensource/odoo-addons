from lxml import etree

from odoo import Command
from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, tagged
from odoo.tests.common import new_test_user


@tagged("post_install", "-at_install")
class TestInventoryAdjustmentApply(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.location = cls.env.ref("stock.stock_location_stock")
        cls.company = cls.location.company_id
        cls.warehouse = cls.location.warehouse_id
        cls.stock_user = new_test_user(
            cls.env,
            login="inventory_count_test",
            groups="stock.group_stock_user",
            password="Inventory-Test1!",
            email=False,
            context={"no_reset_password": True},
            company_id=cls.company.id,
            company_ids=[Command.set(cls.company.ids)],
        )
        cls.applier = new_test_user(
            cls.env,
            login="inventory_apply_test",
            groups=(
                "stock.group_stock_user,"
                "warehouse_stock_restrictions.group_inventory_adjustment_apply"
            ),
            password="Inventory-Test1!",
            email=False,
            context={"no_reset_password": True},
            company_id=cls.company.id,
            company_ids=[Command.set(cls.company.ids)],
        )
        cls.product = cls.env["product.product"].create(
            {"name": "Count test product", "type": "product", "tracking": "lot"}
        )
        cls.lot = cls.env["stock.lot"].create(
            {
                "name": "COUNT-APPLY",
                "product_id": cls.product.id,
                "company_id": cls.company.id,
            }
        )
        cls.quant = cls.env["stock.quant"].create(
            {
                "product_id": cls.product.id,
                "location_id": cls.location.id,
                "lot_id": cls.lot.id,
                "quantity": 12,
            }
        )

    def _enter_count(self, user):
        quant = self.quant.with_user(user)
        quant.write({"inventory_quantity": 15, "inventory_quantity_set": True})
        return quant

    def test_stock_user_can_save_but_cannot_apply(self):
        quant = self._enter_count(self.stock_user)
        with self.assertRaises(UserError), self.cr.savepoint():
            quant.action_apply_inventory()
        self.assertEqual(quant.quantity, 12)
        self.assertEqual(quant.inventory_quantity, 15)
        self.assertTrue(quant.inventory_quantity_set)

    def test_applier_posts_lot_count_without_inventory_administration(self):
        quant = self._enter_count(self.applier)
        quant.action_apply_inventory()
        self.assertEqual(quant.quantity, 15)
        self.assertFalse(quant.inventory_quantity_set)
        move = self.env["stock.move.line"].search(
            [("lot_id", "=", self.lot.id), ("move_id.is_inventory", "=", True)]
        )
        self.assertEqual(move.qty_done, 3)
        self.assertEqual(move.move_id.create_uid, self.applier)
        self.assertFalse(self.applier.has_group("stock.group_stock_manager"))
        self.assertFalse(
            self.location.with_user(self.applier).check_access_rights(
                "write", raise_exception=False
            )
        )
        self.assertFalse(quant.check_access_rights("unlink", raise_exception=False))

    def test_new_group_respects_warehouse_scope(self):
        self.applier.restrict_locations = True
        quant = self._enter_count(self.applier)
        with self.assertRaises(AccessError), self.cr.savepoint():
            quant.action_apply_inventory()
        self.assertEqual(quant.quantity, 12)
        self.assertTrue(quant.inventory_quantity_set)
        self.applier.allowed_warehouse_ids = self.warehouse
        quant.action_apply_inventory()
        self.assertEqual(quant.quantity, 15)

    def test_existing_warehouse_permission_still_applies(self):
        self.stock_user.write(
            {
                "restrict_locations": True,
                "allowed_warehouse_ids": [Command.set(self.warehouse.ids)],
            }
        )
        quant = self._enter_count(self.stock_user)
        quant.action_apply_inventory()
        self.assertEqual(quant.quantity, 15)

    def test_browser_apply_actions_follow_group(self):
        view_id = self.env.ref("stock.view_stock_quant_tree_inventory_editable").id
        for user, can_apply in ((self.stock_user, False), (self.applier, True)):
            view = self.env["stock.quant"].with_user(user).get_view(view_id, "tree")
            arch = etree.fromstring(view["arch"])
            self.assertEqual(
                bool(arch.xpath("//button[@name='action_apply_inventory']")),
                can_apply,
            )
            self.assertEqual(
                bool(arch.xpath("//header/button[@string='Apply']")),
                can_apply,
            )
        quant = self._enter_count(self.applier)
        wizard = self.env["stock.inventory.adjustment.name"].with_user(self.applier)
        wizard.create({"quant_ids": [Command.set(quant.ids)]}).action_apply()
        self.assertEqual(quant.quantity, 15)
        self.assertTrue(
            self.env["stock.inventory.conflict"]
            .with_user(self.applier)
            .check_access_rights("create")
        )

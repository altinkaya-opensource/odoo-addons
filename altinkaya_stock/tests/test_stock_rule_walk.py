from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestStockRuleWalk(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.parent = cls.env["stock.location"].create(
            {"name": "Rule walk parent", "usage": "internal"}
        )
        cls.child = cls.env["stock.location"].create(
            {
                "name": "Rule walk child",
                "usage": "internal",
                "location_id": cls.parent.id,
            }
        )
        cls.picking_type = cls.env["stock.picking.type"].create(
            {"name": "Rule walk", "code": "internal", "sequence_code": "RWK"}
        )
        cls.route = cls.env["stock.route"].create({"name": "Rule walk route"})
        cls.product = cls.env["product.product"].create(
            {
                "name": "Rule walk product",
                "type": "product",
                "route_ids": [(6, 0, cls.route.ids)],
            }
        )
        # A pull rule from a sublocation into its parent, as on rule 619: the walk
        # goes parent -> child -> parent and finds the same rule again.
        cls.rule = cls.env["stock.rule"].create(
            {
                "name": "Rule walk child to parent",
                "action": "pull",
                "procure_method": "make_to_order",
                "route_id": cls.route.id,
                "location_src_id": cls.child.id,
                "location_dest_id": cls.parent.id,
                "picking_type_id": cls.picking_type.id,
            }
        )

    def test_archived_rule_does_not_close_a_loop(self):
        self.rule.active = False
        rules = self.product.with_context(active_test=False)._get_rules_from_location(
            self.parent
        )
        self.assertFalse(rules)

    def test_active_rule_is_still_read(self):
        self.rule.procure_method = "make_to_stock"
        rules = self.product._get_rules_from_location(self.parent)
        self.assertEqual(rules, self.rule)

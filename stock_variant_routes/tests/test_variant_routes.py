from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestVariantRoutes(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.route, cls.other_route = cls.env["stock.route"].create(
            [
                {"name": "Variant routes test", "product_selectable": True},
                {"name": "Variant routes other", "product_selectable": True},
            ]
        )
        cls.product = cls.env["product.product"].create(
            {"name": "Variant routes product", "type": "product"}
        )
        cls.template = cls.product.product_tmpl_id
        cls.template.route_ids = False
        cls._new_request()

    @classmethod
    def _new_request(cls):
        """Write and forget everything, as between two requests."""
        cls.env.flush_all()
        cls.env.invalidate_all()

    def test_route_archived_on_creation_works_once_restored(self):
        """A proposed route is created archived and restored on approval."""
        route = self.env["stock.route"].create(
            {
                "name": "Variant routes proposal",
                "product_selectable": True,
                "product_ids": [(6, 0, self.template.ids)],
            }
        )
        route.toggle_active()
        self._new_request()
        self.assertFalse(self.product.route_ids)
        route.action_unarchive()
        self._new_request()
        self.assertEqual(self.product.route_ids, route)

    def test_archived_route_set_on_template_works_once_restored(self):
        self.route.action_archive()
        self.template.route_ids = self.route
        self._new_request()
        self.assertFalse(self.product.route_ids)
        self.route.action_unarchive()
        self._new_request()
        self.assertEqual(self.product.route_ids, self.route)

    def test_template_change_keeps_archived_route(self):
        self.template.route_ids = self.route
        self.route.action_archive()
        self._new_request()
        self.template.route_ids = [(4, self.other_route.id)]
        self._new_request()
        self.assertEqual(self.product.route_ids, self.other_route)
        self.route.action_unarchive()
        self._new_request()
        self.assertEqual(self.product.route_ids, self.route | self.other_route)

    def test_archived_variant_route_still_overrides_template(self):
        self.template.route_ids = self.route
        self.product.variant_route_ids = self.other_route
        self._new_request()
        self.assertEqual(self.product.route_ids, self.other_route)
        self.other_route.action_archive()
        self._new_request()
        self.assertFalse(self.product.route_ids)
        self.other_route.action_unarchive()
        self._new_request()
        self.assertEqual(self.product.route_ids, self.other_route)

    def test_result_does_not_depend_on_the_flushing_environment(self):
        self.route.action_archive()
        self.template.route_ids = self.route
        self._new_request()
        field = self.product._fields["route_ids"]
        for active_test in (True, False):
            env = self.env(context={"active_test": active_test})
            env.add_to_compute(field, self.product)
            env.flush_all()
            env.invalidate_all()
            product = self.product.with_context(active_test=False)
            self.assertEqual(product.route_ids, self.route)

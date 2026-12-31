from odoo.tests.common import TransactionCase, tagged

LOGGER = "odoo.addons.product_attribute_types.models.product"


@tagged("post_install", "-at_install")
class TestNumericValue(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.attribute = cls.env["product.attribute"].create(
            {"name": "Bugsink Test Length", "attr_type": "numeric"}
        )

    def test_new_value_gets_its_number_without_errors(self):
        """Adding "17.7" to a numeric attribute logs nothing (Bugsink ODOO-233)."""
        with self.assertNoLogs(LOGGER, level="ERROR"):
            self.attribute.write({"value_ids": [(0, 0, {"name": "17.7"})]})

        self.assertEqual(self.attribute.value_ids.numeric_value, 17.7)

    def test_create_and_edit_value_gets_its_number(self):
        """The "Create and Edit" dialog sends the name in the context only."""
        value = (
            self.env["product.attribute.value"]
            .with_context(
                default_attribute_id=self.attribute.id, default_name="553,5 mm"
            )
            .create({})
        )

        self.assertEqual(value.numeric_value, 553.5)

    def test_range_name_has_no_number(self):
        self.attribute.write({"value_ids": [(0, 0, {"name": "6-16 mm"})]})

        self.assertFalse(self.attribute.value_ids.numeric_value)

    def test_onchange_with_empty_name_logs_nothing(self):
        value = self.env["product.attribute.value"].new(
            {"attribute_id": self.attribute.id, "name": False}
        )

        with self.assertNoLogs(LOGGER, level="ERROR"):
            value.onchange_name()

        self.assertFalse(value.numeric_value)

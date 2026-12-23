from odoo.tests.common import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestTaxTotals(TransactionCase):
    def test_only_the_total_is_rounded_to_two_decimals(self):
        """The untaxed and tax amounts keep the decimals the order stores."""
        currency = self.env.ref("base.USD")
        currency.rounding = 0.0001
        tax_model = self.env["account.tax"].with_context(lang="en_US")
        tax = tax_model.create({"name": "QA 20%", "amount": 20})
        line = tax_model._convert_to_tax_base_line_dict(
            self.env["sale.order.line"],
            currency=currency,
            taxes=tax,
            price_unit=17.12935,
            quantity=2,
            price_subtotal=34.2587,
        )
        totals = tax_model._prepare_tax_totals([line], currency)
        group = totals["groups_by_subtotal"][totals["subtotals_order"][0]][0]

        self.assertEqual(totals["amount_total"], 41.11)
        self.assertIn("41.11", totals["formatted_amount_total"])
        self.assertNotIn("41.1104", totals["formatted_amount_total"])
        self.assertIn("34.2587", totals["formatted_amount_untaxed"])
        self.assertIn("6.8517", group["formatted_tax_group_amount"])

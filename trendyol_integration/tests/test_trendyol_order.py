# Copyright 2026 Ahmet Yigit Budak (https://github.com/yibudak)
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

import json
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock, patch

from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged

from odoo.addons.queue_job.tests.common import trap_jobs

from .common import TrendyolTestCase


class TestTrendyolOrder(TrendyolTestCase):
    def test_missing_customer_identity_never_reuses_a_placeholder_partner(self):
        Partner = self.env["res.partner"]
        for customer_id in (0, "0", None, False, "", " ", "None", "False", -1):
            with self.subTest(customer_id=customer_id):
                placeholder = Partner.create(
                    {
                        "name": "Placeholder Customer",
                        "trendyol_customer_id": str(customer_id),
                    }
                )
                partner_count = Partner.search_count([])
                with self.assertRaises(UserError):
                    self.env["trendyol.order"]._get_or_create_main_partner(
                        self.backend,
                        {
                            "customerId": customer_id,
                            "invoiceAddress": {"fullName": "Different Customer"},
                        },
                    )
                self.assertEqual(Partner.search_count([]), partner_count)
                self.assertEqual(placeholder.trendyol_customer_id, str(customer_id))

    def test_valid_customer_identity_reuses_the_matching_customer(self):
        partner = self.env["res.partner"].create(
            {"name": "Known Customer", "trendyol_customer_id": "987654321"}
        )
        for customer_id in (987654321, "987654321"):
            with self.subTest(customer_id=customer_id):
                imported = self.env["trendyol.order"]._get_or_create_main_partner(
                    self.backend, {"customerId": customer_id}
                )
                self.assertEqual(imported, partner)

    def test_vat_match_replaces_placeholder_customer_identity(self):
        partner = self.env["res.partner"].create(
            {
                "name": "Known Company",
                "vat": "8001234007",
                "trendyol_customer_id": "0",
            }
        )
        imported = self.env["trendyol.order"]._get_or_create_main_partner(
            self.backend,
            {
                "customerId": 987654321,
                "invoiceAddress": {"taxNumber": partner.vat},
            },
        )
        self.assertEqual(imported, partner)
        self.assertEqual(partner.trendyol_customer_id, "987654321")

    def test_confirm_queues_the_einvoice_registration_check(self):
        sale, _order = self._create_sale_and_order(package_id="VKN-CHECK")
        partner = sale.partner_id
        partner.with_context(no_vat_validation=True).vat = "9999999905"
        sale.ignore_exception = True

        with trap_jobs() as trap:
            sale.with_context(bypass_risk=True).action_confirm()

        self.assertIn(sale.state, ("sale", "done"))
        trap.assert_jobs_count(1, only=partner.check_einvoice_registered_user)

    def test_customer_identity_refresh_preserves_corrected_order_partners(self):
        sale, order = self._create_sale_and_order(package_id="CUSTOMER-REFRESH")
        order.trendyol_customer_id = "0"
        partners = (sale.partner_id, sale.partner_invoice_id, sale.partner_shipping_id)

        order._update_from_trendyol_data({"status": "Created", "customerId": 987654321})
        order._update_from_trendyol_data({"status": "Created", "customerId": 0})

        self.assertEqual(order.trendyol_customer_id, "987654321")
        self.assertEqual(
            (sale.partner_id, sale.partner_invoice_id, sale.partner_shipping_id),
            partners,
        )

    def test_missing_identity_keeps_polling_cursor_and_creates_no_order(self):
        old_cursor = fields.Datetime.now() - timedelta(hours=1)
        self.backend.last_order_sync = old_cursor
        data = {
            "shipmentPackageId": "MISSING-CUSTOMER",
            "orderNumber": "MISSING-CUSTOMER",
            "status": "Created",
            "customerId": 0,
            "invoiceAddress": {"fullName": "Different Customer"},
        }
        client = SimpleNamespace(
            get_orders=lambda **_kwargs: {"content": [data], "totalPages": 1}
        )
        partner_count = self.env["res.partner"].search_count([])
        order_count = self.env["sale.order"].search_count([])

        with patch.object(type(self.backend), "_get_api_client", return_value=client):
            self.backend._import_orders()

        self.assertEqual(self.backend.last_order_sync, old_cursor)
        self.assertEqual(self.env["res.partner"].search_count([]), partner_count)
        self.assertEqual(self.env["sale.order"].search_count([]), order_count)

    def test_existing_order_refreshes_cargo_without_status_change(self):
        _sale, order = self._create_sale_and_order(status="created")

        imported = self.env["trendyol.order"]._import_order(
            self.backend,
            {
                "shipmentPackageId": order.trendyol_package_id,
                "orderNumber": order.trendyol_order_number,
                "status": "Created",
                "cargoProviderName": "Updated Cargo",
                "cargoTrackingNumber": "TRACK-2",
                "cargoTrackingLink": "https://tracking.example/2",
                "lines": [],
            },
        )

        self.assertEqual(imported, order)
        self.assertEqual(order.cargo_provider_name, "Updated Cargo")
        self.assertEqual(order.cargo_tracking_number, "TRACK-2")
        self.assertEqual(order.cargo_tracking_link, "https://tracking.example/2")

    def test_empty_cargo_payload_keeps_stored_tracking(self):
        _sale, order = self._create_sale_and_order(package_id="EMPTY-CARGO")
        order.write(
            {
                "cargo_provider_name": "Stored Cargo",
                "cargo_tracking_number": "TRACK-1",
                "cargo_tracking_link": "https://tracking.example/1",
            }
        )

        order._update_from_trendyol_data(
            {
                "status": "Created",
                "cargoProviderName": None,
                "cargoTrackingNumber": None,
                "cargoTrackingLink": "",
            }
        )

        self.assertEqual(order.cargo_provider_name, "Stored Cargo")
        self.assertEqual(order.cargo_tracking_number, "TRACK-1")
        self.assertEqual(order.cargo_tracking_link, "https://tracking.example/1")

    def test_current_line_schema_is_used_for_api_operations(self):
        _sale, order = self._create_sale_and_order()
        order.raw_data = json.dumps({"lines": [{"lineId": 987, "quantity": 2}]})

        self.assertEqual(order._get_trendyol_lines(), [{"lineId": 987, "quantity": 2}])

    def test_current_line_schema_prepares_price_and_discount(self):
        product = self.env["product.product"].create(
            {
                "name": "Current Schema Product",
                "default_code": "TY-SKU",
                "type": "product",
                "detailed_type": "product",
            }
        )
        sale, _order = self._create_sale_and_order(package_id="PRICE")

        discount_detail = {
            "lineItemPrice": 70,
            "lineItemSellerDiscount": 20,
            "lineItemTyDiscount": 10,
        }
        vals = self.env["trendyol.order"]._prepare_line_values(
            self.backend,
            sale,
            {
                "stockCode": product.default_code,
                "quantity": 2,
                "lineUnitPrice": 70,
                "lineGrossAmount": 100,
                "lineSellerDiscount": 20,
                "lineTyDiscount": 10,
                "discountDetails": [discount_detail, discount_detail],
                "vatRate": 20,
            },
        )

        self.assertEqual(vals["product_id"], product.id)
        self.assertEqual(vals["price_unit"], 100)
        self.assertAlmostEqual(vals["discount"], 30)

    def test_package_discount_is_applied_once(self):
        """Package 4179939176: 753 gross - 40 seller discount = 713."""
        sale, _order = self._create_sale_and_order(package_id="DISCOUNT")
        lines = [
            ("TY-BLUE", 420.0, 22.31, 397.69),
            ("TY-WHITE", 333.0, 17.69, 315.31),
        ]
        net_total = 0.0
        for code, gross, discount, net in lines:
            self.env["product.product"].create(
                {
                    "name": code,
                    "default_code": code,
                    "type": "product",
                    "detailed_type": "product",
                }
            )
            vals = self.env["trendyol.order"]._prepare_line_values(
                self.backend,
                sale,
                {
                    "stockCode": code,
                    "quantity": 1,
                    "amount": gross,
                    "lineGrossAmount": gross,
                    "price": net,
                    "lineUnitPrice": net,
                    "discount": discount,
                    "lineSellerDiscount": discount,
                    "tyDiscount": 0.0,
                    "lineTyDiscount": 0.0,
                    "discountDetails": [
                        {
                            "lineItemPrice": net,
                            "lineItemSellerDiscount": discount,
                            "lineItemTyDiscount": 0.0,
                        }
                    ],
                    "vatRate": 10.0,
                },
            )
            self.assertEqual(vals["price_unit"], gross)
            net_total += vals["price_unit"] * (1 - vals["discount"] / 100)

        self.assertAlmostEqual(net_total, 713.0, places=2)

    def test_order_cursor_is_kept_when_one_package_fails(self):
        old_cursor = fields.Datetime.now() - timedelta(hours=1)
        self.backend.last_order_sync = old_cursor
        client = SimpleNamespace(
            get_orders=lambda **_kwargs: {
                "content": [
                    {"shipmentPackageId": 1},
                    {"shipmentPackageId": 2},
                ],
                "totalPages": 1,
            }
        )

        def import_order(_model, _backend, data):
            if data["shipmentPackageId"] == 2:
                raise ValueError("broken package")
            return True

        OrderClass = type(self.env["trendyol.order"])
        with (
            patch.object(type(self.backend), "_get_api_client", return_value=client),
            patch.object(
                OrderClass,
                "_import_order",
                autospec=True,
                side_effect=import_order,
            ),
        ):
            self.backend._import_orders()

        self.assertEqual(self.backend.last_order_sync, old_cursor)

    def test_sanitize_partner_vat_drops_invalid_number(self):
        Order = self.env["trendyol.order"]
        self.assertFalse(Order._sanitize_partner_vat("80012349540"))
        self.assertFalse(Order._sanitize_partner_vat(""))
        self.assertEqual(Order._sanitize_partner_vat("11111111111"), "11111111111")
        self.assertEqual(Order._sanitize_partner_vat("2222222222"), "2222222222")

    def test_sanitize_partner_vat_uses_valid_vkn_prefix(self):
        Order = self.env["trendyol.order"]
        PartnerClass = type(self.env["res.partner"])
        with patch.object(
            PartnerClass,
            "check_vat_tr",
            side_effect=lambda vat: vat == "8001234007",
        ):
            self.assertEqual(Order._sanitize_partner_vat("8001234007"), "8001234007")
            self.assertEqual(Order._sanitize_partner_vat("80012340070"), "8001234007")

    def test_main_partner_created_without_invalid_vat(self):
        partner = self.env["trendyol.order"]._get_or_create_main_partner(
            self.backend,
            {
                "customerId": 987654321,
                "invoiceAddress": {
                    "company": "WARMER INNOVATION",
                    "taxNumber": "80012349540",
                    "firstName": "Ali",
                    "lastName": "Yilmaz",
                    "address1": "Test Street 1",
                    "city": "Ankara",
                    "countryCode": "TR",
                },
            },
        )
        self.assertEqual(partner.name, "WARMER INNOVATION")
        self.assertFalse(partner.vat)
        self.assertEqual(partner.company_type, "company")
        self.assertEqual(partner.trendyol_customer_id, "987654321")

    def test_create_main_partner_drops_vat_on_validation_error(self):
        Partner = self.env["res.partner"]
        created = self.env["trendyol.order"]._create_main_partner(
            Partner,
            {
                "name": "Bad VAT Co",
                "vat": "80012349540",
                "company_type": "company",
                "country_id": self.env.ref("base.tr").id,
            },
        )
        self.assertFalse(created.vat)
        self.assertEqual(created.name, "Bad VAT Co")

    def _patch_create_failing_on_vat(self, Partner, message_template):
        PartnerClass = type(Partner)
        real_create = PartnerClass.create

        def create_side_effect(this, vals):
            if isinstance(vals, dict) and vals.get("vat"):
                raise ValidationError(message_template % vals["vat"])
            return real_create(this, vals)

        return patch.object(PartnerClass, "create", create_side_effect)

    def test_create_main_partner_reuses_same_company_on_duplicate_vat(self):
        Partner = self.env["res.partner"]
        existing = Partner.create(
            {
                "name": "Same Company VAT",
                "vat": "8001234007",
                "company_id": self.env.company.id,
                "trendyol_customer_id": "0",
            }
        )
        with self._patch_create_failing_on_vat(
            Partner, "The VAT %s already exists in another partner."
        ):
            reused = self.env["trendyol.order"]._create_main_partner(
                Partner,
                {
                    "name": "New Import",
                    "vat": "8001234007",
                    "company_id": self.env.company.id,
                    "trendyol_customer_id": "987654321",
                    "company_type": "company",
                    "country_id": self.env.ref("base.tr").id,
                },
            )

        self.assertEqual(reused, existing)
        self.assertEqual(existing.trendyol_customer_id, "987654321")

    def test_create_main_partner_does_not_reuse_other_company_on_duplicate_vat(self):
        Partner = self.env["res.partner"]
        other_company = self.env["res.company"].create({"name": "Other Trendyol Co"})
        other = Partner.create(
            {
                "name": "Other Company VAT",
                "vat": "8001234007",
                "company_id": other_company.id,
            }
        )
        with self._patch_create_failing_on_vat(
            Partner, "The VAT %s already exists in another partner."
        ):
            created = self.env["trendyol.order"]._create_main_partner(
                Partner,
                {
                    "name": "This Company Import",
                    "vat": "8001234007",
                    "company_id": self.env.company.id,
                    "trendyol_customer_id": "ty-other-co",
                    "company_type": "company",
                    "country_id": self.env.ref("base.tr").id,
                },
            )

        self.assertNotEqual(created, other)
        self.assertFalse(created.vat)
        self.assertEqual(created.trendyol_customer_id, "ty-other-co")
        self.assertEqual(created.company_id, self.env.company)
        self.assertFalse(other.trendyol_customer_id)

    def test_create_main_partner_does_not_reuse_on_invalid_vat_error(self):
        Partner = self.env["res.partner"]
        decoy = Partner.create({"name": "Decoy VAT Partner"})
        search_mock = Mock(return_value=decoy)
        with self._patch_create_failing_on_vat(
            Partner,
            "The VAT number [%s] for partner [X] does not seem to be valid.",
        ):
            created = self.env["trendyol.order"]._create_main_partner(
                SimpleNamespace(create=Partner.create, search=search_mock),
                {
                    "name": "Invalid VAT Import",
                    "vat": "80012349540",
                    "company_id": self.env.company.id,
                    "trendyol_customer_id": "ty-invalid-reuse",
                    "company_type": "company",
                    "country_id": self.env.ref("base.tr").id,
                },
            )

        search_mock.assert_not_called()
        self.assertNotEqual(created, decoy)
        self.assertFalse(created.vat)
        self.assertEqual(created.trendyol_customer_id, "ty-invalid-reuse")
        self.assertFalse(decoy.trendyol_customer_id)


@tagged("post_install", "-at_install")
class TestTrendyolOrderTaxes(TrendyolTestCase):
    """Run after every module loads: some add tax recompute triggers."""

    def test_customer_change_keeps_marketplace_taxes(self):
        """A new customer must not swap the VAT-included API tax."""
        Tax = self.env["account.tax"]
        included_tax = Tax.create(
            {
                "name": "TY VAT 10 Included",
                "amount": 10,
                "price_include": True,
                "type_tax_use": "sale",
            }
        )
        excluded_tax = Tax.create(
            {"name": "TY VAT 10", "amount": 10, "type_tax_use": "sale"}
        )
        product = self.env["product.product"].create(
            {
                "name": "Marketplace Tax Product",
                "type": "product",
                "detailed_type": "product",
                "taxes_id": [(6, 0, excluded_tax.ids)],
            }
        )
        fiscal_position = self.env["account.fiscal.position"].create(
            {"name": "Marketplace Fiscal Position"}
        )
        pricelist = self.env["product.pricelist"].create(
            {"name": "Marketplace Tax Pricelist"}
        )
        sale, _order = self._create_sale_and_order(package_id="TAX")
        sale.write(
            {"pricelist_id": pricelist.id, "fiscal_position_id": fiscal_position.id}
        )
        line = self.env["sale.order.line"].create(
            {
                "order_id": sale.id,
                "product_id": product.id,
                "price_unit": 110,
                "tax_id": [(6, 0, included_tax.ids)],
            }
        )

        sale.partner_id = self.env["res.partner"].create(
            {"name": "Real Customer", "property_product_pricelist": pricelist.id}
        )

        self.assertNotEqual(sale.fiscal_position_id, fiscal_position)
        self.assertEqual(line.tax_id, included_tax)
        self.assertAlmostEqual(sale.amount_total, 110)

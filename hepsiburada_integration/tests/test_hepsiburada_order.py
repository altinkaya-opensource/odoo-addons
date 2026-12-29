# Copyright 2026 Ahmet Yigit Budak (https://github.com/yibudak)
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

from types import SimpleNamespace

from odoo.addons.queue_job.tests.common import trap_jobs

from .common import HepsiburadaCommon


class TestHepsiburadaOrder(HepsiburadaCommon):
    def _create_binding(self, order_number, hb_status="packaged"):
        partner = self.env["res.partner"].create({"name": "HB Customer"})
        sale = self.env["sale.order"].create(
            {
                "partner_id": partner.id,
                "partner_invoice_id": partner.id,
                "partner_shipping_id": partner.id,
                "warehouse_id": self.backend.warehouse_ids[:1].id,
                "pricelist_id": self.backend.pricelist_id.id,
            }
        )
        return self.env["hepsiburada.order"].create(
            {
                "odoo_id": sale.id,
                "backend_id": self.backend.id,
                "hb_order_number": order_number,
                "hb_status": hb_status,
            }
        )

    def _confirm_like_the_import(self, order_number, vat):
        sale = self._create_binding(order_number).odoo_id
        sale.partner_id.with_context(no_vat_validation=True).vat = vat
        sale.ignore_exception = True
        with trap_jobs() as trap:
            sale.with_context(bypass_risk=True).action_confirm()
        self.assertIn(sale.state, ("sale", "done"))
        return sale.partner_id, trap

    def test_confirm_queues_the_einvoice_registration_check(self):
        partner, trap = self._confirm_like_the_import("ORDER-VKN", "9999999905")

        trap.assert_jobs_count(1, only=partner.check_einvoice_registered_user)

    def test_confirm_skips_the_check_for_the_placeholder_vat(self):
        partner, trap = self._confirm_like_the_import("ORDER-TCKN", "11111111111")

        trap.assert_jobs_count(0, only=partner.check_einvoice_registered_user)

    def test_prepare_line_values_matches_bracketed_merchant_sku(self):
        product = self.env["product.product"].create(
            {
                "name": "HB Product",
                "default_code": "HB-SKU",
                "detailed_type": "product",
            }
        )
        backend = SimpleNamespace(
            company_id=self.env.company,
            default_product_id=False,
            default_vat_rate=20.0,
        )
        sale = SimpleNamespace(id=25, name="SS-HB")

        values = self.env["hepsiburada.order"]._prepare_line_values(
            backend,
            sale,
            {
                "merchantSku": "[HB-SKU]",
                "quantity": 1,
                "price": {"amount": 100},
            },
        )

        self.assertEqual(values["product_id"], product.id)

    def _prepare_line(self, item):
        backend = SimpleNamespace(
            company_id=self.env.company,
            default_product_id=False,
            default_vat_rate=20.0,
        )
        sale = SimpleNamespace(id=25, name="SS-HB")
        return self.env["hepsiburada.order"]._prepare_line_values(
            backend,
            sale,
            {"quantity": 1, "price": {"amount": 100}, **item},
        )

    def test_merchant_sku_wins_over_product_barcode(self):
        """Hepsiburada's locked EAN may belong to another Odoo product."""
        ean_product = self.env["product.product"].create(
            {
                "name": "EAN Owner",
                "default_code": "HB-EAN",
                "barcode": "HB-EAN-1",
                "detailed_type": "product",
            }
        )
        sku_product = self.env["product.product"].create(
            {
                "name": "Sold Product",
                "default_code": "HB-SOLD",
                "detailed_type": "product",
            }
        )

        values = self._prepare_line(
            {"merchantSku": "HB-SOLD", "productBarcode": ean_product.barcode}
        )

        self.assertEqual(values["product_id"], sku_product.id)

    def test_ambiguous_merchant_sku_falls_back_to_product_barcode(self):
        # Internal references repeat across the variants of one template.
        attribute = self.env["product.attribute"].create(
            {
                "name": "HB Size",
                "value_ids": [(0, 0, {"name": "S"}), (0, 0, {"name": "L"})],
            }
        )
        template = self.env["product.template"].create(
            {
                "name": "HB Twin",
                "detailed_type": "product",
                "attribute_line_ids": [
                    (
                        0,
                        0,
                        {
                            "attribute_id": attribute.id,
                            "value_ids": [(6, 0, attribute.value_ids.ids)],
                        },
                    )
                ],
            }
        )
        template.product_variant_ids.write({"default_code": "HB-TWIN"})
        ean_product = self.env["product.product"].create(
            {"name": "EAN Owner", "barcode": "HB-EAN-2", "detailed_type": "product"}
        )

        values = self._prepare_line(
            {"merchantSku": "HB-TWIN", "productBarcode": ean_product.barcode}
        )

        self.assertEqual(values["product_id"], ean_product.id)

    def test_packages_are_tracked_independently(self):
        binding = self._create_binding("ORDER-MULTI")

        binding._upsert_package(
            {"packageNumber": "PKG-1", "barcode": "BAR-1"},
            "delivered",
        )
        binding._upsert_package(
            {"packageNumber": "PKG-2", "barcode": "BAR-2"},
            "packaged",
        )
        line = self.env["hepsiburada.order.line"].create(
            {
                "hb_order_id": binding.id,
                "hb_line_item_id": "LINE-UNASSIGNED",
                "quantity": 1,
                "status": "packaged",
            }
        )
        binding._sync_from_packages()

        self.assertEqual(binding.package_count, 2)
        self.assertFalse(binding.hb_package_number)
        self.assertEqual(binding.hb_status, "in_transit")
        self.assertTrue(binding.package_mapping_incomplete)

        line.package_id = binding.package_ids[0]
        binding._sync_from_packages()
        self.assertFalse(binding.package_mapping_incomplete)

    def test_line_cancellation_does_not_cancel_the_package(self):
        binding = self._create_binding("ORDER-PARTIAL")
        package = binding._upsert_package({"packageNumber": "PKG-PARTIAL"}, "packaged")
        lines = self.env["hepsiburada.order.line"].create(
            [
                {
                    "hb_order_id": binding.id,
                    "package_id": package.id,
                    "hb_line_item_id": "LINE-1",
                    "quantity": 1,
                    "status": "packaged",
                },
                {
                    "hb_order_id": binding.id,
                    "package_id": package.id,
                    "hb_line_item_id": "LINE-2",
                    "quantity": 1,
                    "status": "packaged",
                },
            ]
        )

        def cancel_line(line_item_id):
            self.env["hepsiburada.order"]._import_order(
                self.backend,
                {
                    "packageNumber": "PKG-PARTIAL",
                    "_hb_status": "cancelled",
                    "_status_scope": "line",
                    "items": [
                        {
                            "orderNumber": "ORDER-PARTIAL",
                            "lineItemId": line_item_id,
                            "quantity": 1,
                        }
                    ],
                },
            )

        cancel_line("LINE-1")

        self.assertEqual(lines[0].status, "cancelled")
        self.assertEqual(lines[1].status, "packaged")
        self.assertEqual(package.hb_status, "packaged")
        self.assertEqual(binding.hb_status, "packaged")
        self.assertNotEqual(binding.odoo_id.state, "cancel")

        cancel_line("LINE-2")

        self.assertEqual(binding.hb_status, "cancelled")

    def test_tracking_number_is_written_to_outgoing_picking(self):
        binding = self._create_binding("ORDER-TRACKING")
        group = self.env["procurement.group"].create(
            {
                "name": binding.odoo_id.name,
                "sale_id": binding.odoo_id.id,
            }
        )
        picking_type = self.env["stock.picking.type"].search(
            [
                ("code", "=", "outgoing"),
                ("warehouse_id", "=", self.backend.warehouse_ids[:1].id),
            ],
            limit=1,
        )
        picking = self.env["stock.picking"].create(
            {
                "picking_type_id": picking_type.id,
                "location_id": picking_type.default_location_src_id.id,
                "location_dest_id": self.env.ref("stock.stock_location_customers").id,
                "partner_id": binding.odoo_id.partner_id.id,
                "group_id": group.id,
                "sale_id": binding.odoo_id.id,
            }
        )

        binding._upsert_package(
            {"packageNumber": "PKG-TRACK", "trackingInfoCode": "TRACK-1"},
            "in_transit",
        )
        binding._sync_from_packages()

        self.assertEqual(binding.cargo_tracking_number, "TRACK-1")
        self.assertEqual(picking.carrier_tracking_ref, "TRACK-1")

    def test_shipping_address_is_not_reused_by_customer_id(self):
        main_partner = self.env["res.partner"].create({"name": "HB Customer"})
        base_values = {
            "customerId": "CUSTOMER-1",
            "recipientName": "Recipient",
            "shippingCity": "Istanbul",
            "shippingCountryCode": "TR",
        }
        first = self.env["hepsiburada.order"]._get_or_create_shipping_partner(
            self.backend,
            {**base_values, "shippingAddressDetail": "First address"},
            main_partner,
        )
        second = self.env["hepsiburada.order"]._get_or_create_shipping_partner(
            self.backend,
            {**base_values, "shippingAddressDetail": "Second address"},
            main_partner,
        )

        self.assertNotEqual(first, second)
        self.assertNotEqual(first.hb_address_id, second.hb_address_id)

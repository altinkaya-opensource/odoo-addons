# Copyright (C) 2026 Altinkaya Enclosures
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from unittest.mock import Mock

import cups

from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase

READY = {"printer-state": 3, "printer-is-accepting-jobs": True}
REPORT_XMLID = "delivery_package_barcode.test_invoice_report"


@tagged("post_install", "-at_install")
class TestPrinterCheck(TransactionCase):
    """Güncelle refuses before it changes anything when a printer is not ready."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, lang="en_US"))
        server = cls.env["printing.server"].create(
            {"name": "Test CUPS", "address": "cups.invalid"}
        )
        printer = cls.env["printing.printer"]
        cls.invoice_printer = printer.create(
            {
                "name": "Invoice printer",
                "system_name": "invoice",
                "server_id": server.id,
            }
        )
        cls.label_printer = printer.create(
            {"name": "Label printer", "system_name": "label", "server_id": server.id}
        )
        cls.report = cls.env["ir.actions.report"].create(
            {
                "name": "Test invoice",
                "model": "account.move",
                "report_name": "delivery_package_barcode.test_invoice",
                "printing_printer_id": cls.invoice_printer.id,
            }
        )
        cls.env["ir.model.data"].create(
            {
                "module": "delivery_package_barcode",
                "name": "test_invoice_report",
                "model": "ir.actions.report",
                "res_id": cls.report.id,
            }
        )
        cls.carrier = cls.env["delivery.carrier"].search([], limit=1)
        cls.carrier.default_printer_id = cls.label_printer
        cls.partner = cls.env["res.partner"].create({"name": "Printer check customer"})
        picking_type = cls.env["stock.picking.type"].search(
            [("code", "=", "outgoing")], limit=1
        )
        cls.pickings = cls.env["stock.picking"].create(
            [
                {
                    "partner_id": cls.partner.id,
                    "picking_type_id": picking_type.id,
                    "location_id": picking_type.default_location_src_id.id,
                    "location_dest_id": cls.env.ref(
                        "stock.stock_location_customers"
                    ).id,
                    "carrier_id": cls.carrier.id,
                }
                for _ in range(2)
            ]
        )

    def setUp(self):
        super().setUp()
        picking_class = type(self.env["stock.picking"])
        self.patch(picking_class, "_invoice_report_xmlid", lambda *args: REPORT_XMLID)
        # Done, outgoing, Can Invoice: covered by test_package_and_invoice.
        self.patch(picking_class, "_check_package_and_invoice", lambda self: None)
        self.states = {"invoice": dict(READY), "label": dict(READY)}
        self.connection = Mock()
        self.connection.getPrinterAttributes.side_effect = (
            lambda name, requested_attributes: self.states[name]
        )
        self.patch(
            type(self.env["printing.server"]),
            "_open_connection",
            lambda server, raise_on_error=False: self.connection,
        )
        self.merge = Mock(side_effect=AssertionError("Unexpected merge"))
        self.patch(type(self.env["merge.picking"]), "action_merge", self.merge)
        self.action_post = Mock(side_effect=AssertionError("Unexpected posting"))
        self.patch(type(self.env["account.move"]), "action_post", self.action_post)

    def _assert_refused(self, message):
        with self.assertRaisesRegex(UserError, message):
            self.pickings.package_and_invoice(2, 5.0)
        self.assertFalse(any(self.pickings.mapped("is_packaged")))
        self.merge.assert_not_called()
        self.action_post.assert_not_called()

    def test_ready_printers_pass(self):
        self.pickings[0]._check_printers_ready()
        asked = [c.args[0] for c in self.connection.getPrinterAttributes.call_args_list]
        self.assertEqual(sorted(asked), ["invoice", "label"])

    def test_unreachable_print_server(self):
        self.connection = False
        self._assert_refused("Invoice printer cannot be reached")

    def test_queue_missing_on_the_server(self):
        self.connection.getPrinterAttributes.side_effect = cups.IPPError(
            1030, "The printer or class does not exist."
        )
        self._assert_refused("Invoice printer cannot be reached")

    def test_paused_invoice_printer(self):
        self.states["invoice"]["printer-state"] = 5
        self._assert_refused("Invoice printer is paused")

    def test_label_printer_rejecting_jobs(self):
        self.states["label"]["printer-is-accepting-jobs"] = False
        self._assert_refused("Label printer is paused or not accepting jobs")

    def test_no_printer_for_the_invoice(self):
        self.report.printing_printer_id = False
        self.env.user.printing_printer_id = False
        self.env["printing.printer"].search([("default", "=", True)]).default = False
        self._assert_refused("No printer is set for report Test invoice")

    def test_no_invoice_report(self):
        self.patch(
            type(self.env["stock.picking"]),
            "_invoice_report_xmlid",
            lambda *args: "delivery_package_barcode.no_such_report",
        )
        self._assert_refused("No invoice report exists")

    def test_blocked_customer_prints_nothing_so_skips_the_check(self):
        self.partner.block_autoinvoicing = True
        self.connection = False
        picking = self.pickings[0]

        picking.package_and_invoice(2, 5.0)

        self.assertTrue(picking.is_packaged)

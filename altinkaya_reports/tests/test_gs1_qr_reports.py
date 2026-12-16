# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from urllib.parse import quote_plus

from lxml import html as lxml_html

from odoo import Command
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestGs1QrReports(TransactionCase):
    def test_picking_report_carries_gs1_qr(self):
        picking = self.env["stock.picking"].search([("move_ids", "!=", False)], limit=1)
        if not picking:
            self.skipTest("No picking with moves is available")
        html = self.env["ir.actions.report"]._render_qweb_html(
            "stock.report_picking", picking.ids
        )[0]
        self.assertIn(b"barcode_type=QR", html)
        self.assertNotIn(b"Code128", html)
        self.assertNotIn(b"EAN13", html)
        self.assertIn(
            quote_plus(
                self.env["gs1.digital.link"].build_picking_link(picking.name)
            ).encode(),
            html,
        )

    def test_linked_transfer_qrs(self):
        """Print direct neighbors once, even when moves split or share a transfer."""
        product = self.env["product.product"].create(
            {"name": "Transfer QR test", "type": "consu", "detailed_type": "consu"}
        )
        source = self.env.ref("stock.stock_location_stock")
        destination = self.env.ref("stock.stock_location_output")
        move = {
            "name": product.name,
            "product_id": product.id,
            "product_uom": product.uom_id.id,
            "product_uom_qty": 1,
            "location_id": source.id,
            "location_dest_id": destination.id,
        }
        previous, current, first, second, cancelled = self.env["stock.picking"].create(
            [
                {
                    "name": f"QR/TEST/{index}",
                    "picking_type_id": self.env.ref("stock.picking_type_internal").id,
                    "location_id": source.id,
                    "location_dest_id": destination.id,
                    "move_ids": [
                        Command.create(move.copy()),
                        Command.create(move.copy()),
                    ],
                }
                for index in range(5)
            ]
        )
        report = self.env["ir.actions.report"]
        html = report._render_qweb_html("stock.report_picking", current.ids)[0]
        self.assertNotIn(b'name="linked_transfers"', html)

        cancelled.action_cancel()
        current.move_ids[0].move_dest_ids = first.move_ids[0] | second.move_ids
        current.move_ids[1].move_dest_ids = first.move_ids[1] | cancelled.move_ids
        current.move_ids[0].move_orig_ids = previous.move_ids
        html = report._render_qweb_html("stock.report_picking", current.ids)[0]
        rows = lxml_html.fromstring(html).xpath(
            "//table[@name='linked_transfers']/tbody/tr"
        )
        self.assertEqual(len(rows), 3)
        for picking in (previous, first, second):
            (row,) = [row for row in rows if picking.name in row.text_content()]
            direction = "Önceki Transfer" if picking == previous else "Sonraki Transfer"
            self.assertIn(direction, row.text_content())
            link = self.env["gs1.digital.link"].build_picking_link(picking.name)
            self.assertIn(quote_plus(link), row.find(".//img").get("src"))

        html = report._render_qweb_html("stock.report_picking", first.ids)[0]
        (row,) = lxml_html.fromstring(html).xpath(
            "//table[@name='linked_transfers']/tbody/tr"
        )
        self.assertIn("Önceki Transfer", row.text_content())
        self.assertIn(current.name, row.text_content())
        link = self.env["gs1.digital.link"].build_picking_link(current.name)
        self.assertIn(quote_plus(link), row.find(".//img").get("src"))

        html = report._render_qweb_html("stock.report_picking", cancelled.ids)[0]
        self.assertNotIn(b'name="linked_transfers"', html)

    def test_production_report_carries_gs1_qr(self):
        production = self.env["mrp.production"].search(
            [("move_raw_ids", "!=", False)], limit=1
        )
        if not production:
            self.skipTest("No production order with raw material moves is available")
        html = self.env["ir.actions.report"]._render_qweb_html(
            "mrp.report_mrporder", production.ids
        )[0]
        self.assertIn(b"barcode_type=QR", html)
        self.assertNotIn(b"Code128", html)
        self.assertNotIn(b"EAN13", html)
        self.assertIn(
            quote_plus(
                self.env["gs1.digital.link"].build_mo_link(production.name)
            ).encode(),
            html,
        )

from odoo.tests import Form, TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestInvoiceShippingAddress(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, lang="en_US"))
        cls.customer = cls.env["res.partner"].create({"name": "Shipping customer"})
        cls.old_address, cls.new_address = cls.env["res.partner"].create(
            [
                {"name": name, "type": "delivery", "parent_id": cls.customer.id}
                for name in ("Old address", "New address")
            ]
        )
        cls.warehouse = cls.env["stock.warehouse"].search(
            [("company_id", "=", cls.env.company.id)], limit=1
        )

    def _create_picking(self, picking_type=None, **vals):
        picking_type = picking_type or self.warehouse.out_type_id
        customer_location = self.env.ref("stock.stock_location_customers")
        return self.env["stock.picking"].create(
            {
                "partner_id": self.old_address.id,
                "picking_type_id": picking_type.id,
                "location_id": self.warehouse.lot_stock_id.id,
                "location_dest_id": customer_location.id,
                **vals,
            }
        )

    def _create_invoice(self, pickings, move_type="out_invoice"):
        invoice = self.env["account.move"].create(
            {
                "move_type": move_type,
                "partner_id": self.customer.id,
                "address_contact_id": self.old_address.id,
            }
        )
        invoice.picking_ids = pickings
        return invoice

    def test_draft_invoice_updates_done_picking(self):
        picking = self._create_picking()
        picking.state = "done"
        invoice = self._create_invoice(picking)

        invoice.address_contact_id = self.new_address

        self.assertEqual(picking.partner_id, self.new_address)
        self.assertIn(
            "Shipping address changed from Shipping customer, Old address to "
            "Shipping customer, New address",
            picking.message_ids[0].body,
        )

    def test_shipped_picking_keeps_address_and_warns(self):
        shipped = self._create_picking(carrier_tracking_ref="TRACK-1")
        waiting = self._create_picking()
        invoice = self._create_invoice(shipped | waiting)

        invoice.address_contact_id = self.new_address
        result = invoice._onchange_address_contact_id()

        self.assertEqual(shipped.partner_id, self.old_address)
        self.assertEqual(waiting.partner_id, self.new_address)
        self.assertIn(shipped.name, result["warning"]["message"])
        self.assertNotIn(waiting.name, result["warning"]["message"])

    def test_no_warning_before_shipping(self):
        invoice = self._create_invoice(self._create_picking())

        invoice.address_contact_id = self.new_address

        self.assertFalse(invoice._onchange_address_contact_id())

    def test_form_saves_address_on_picking(self):
        picking = self._create_picking()
        invoice = self._create_invoice(picking)

        with Form(invoice) as invoice_form:
            invoice_form.address_contact_id = self.new_address

        self.assertEqual(picking.partner_id, self.new_address)

    def test_posted_invoice_keeps_picking_address(self):
        picking = self._create_picking()
        invoice = self._create_invoice(picking)
        invoice.state = "posted"

        invoice.address_contact_id = self.new_address

        self.assertEqual(picking.partner_id, self.old_address)

    def test_receipts_and_customer_refunds_are_ignored(self):
        receipt = self._create_picking(picking_type=self.warehouse.in_type_id)
        delivery = self._create_picking()

        self._create_invoice(receipt).address_contact_id = self.new_address
        refund = self._create_invoice(delivery, move_type="out_refund")
        refund.address_contact_id = self.new_address

        self.assertEqual(receipt.partner_id, self.old_address)
        self.assertEqual(delivery.partner_id, self.old_address)

    def test_clearing_invoice_address_keeps_picking_address(self):
        picking = self._create_picking()
        invoice = self._create_invoice(picking)

        invoice.address_contact_id = False

        self.assertEqual(picking.partner_id, self.old_address)

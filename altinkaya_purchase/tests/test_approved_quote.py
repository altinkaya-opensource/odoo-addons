# Copyright 2026 Yiğit Budak (https://github.com/yibudak)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
"""Tickets SUPP/2026/0590 and 0615: the approved quotation of an order, its list
column and filters, and the template checkbox that attaches it."""

from lxml import etree

from odoo.exceptions import UserError, ValidationError
from odoo.tests import TransactionCase, tagged
from odoo.tools.safe_eval import safe_eval


@tagged("post_install", "-at_install")
class TestApprovedQuote(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # The assertions read English messages.
        cls.env = cls.env(context=dict(cls.env.context, lang="en_US"))
        supplier = cls.env["res.partner"].create(
            {"name": "Approved Quote Supplier", "supplier_rank": 1, "lang": "en_US"}
        )
        product = cls.env["product.product"].create(
            {
                "name": "Approved Quote Part",
                "detailed_type": "product",
                "purchase_ok": True,
            }
        )

        def make_order():
            return cls.env["purchase.order"].create(
                {
                    "partner_id": supplier.id,
                    "order_line": [
                        (0, 0, {"product_id": product.id, "product_qty": 1.0})
                    ],
                }
            )

        cls.order = make_order()
        cls.other_order = make_order()
        cls.own_file = cls._file("POR-signed.pdf", cls.order)
        cls.other_file = cls._file("other-signed.pdf", cls.other_order)
        cls.template = cls.env["mail.template"].create(
            {
                "name": "Approved Quote Test Template",
                "model_id": cls.env["ir.model"]._get("purchase.order").id,
                "subject": "Signed PI {{ object.name }}",
                "body_html": "<p>Signed PI.</p>",
                "partner_to": "{{ object.partner_id.id }}",
                "attach_approved_quote": True,
            }
        )

    @classmethod
    def _file(cls, name, order):
        return cls.env["ir.attachment"].create(
            {
                "name": name,
                "raw": name.encode(),
                "res_model": "purchase.order",
                "res_id": order.id,
            }
        )

    def test_approved_quote_must_be_a_file_of_the_order(self):
        self.order.approved_quote_attachment_id = self.own_file
        self.assertEqual(self.order.approved_quote_attachment_id, self.own_file)
        with self.assertRaises(ValidationError):
            self.order.approved_quote_attachment_id = self.other_file

    def test_deleting_the_file_empties_the_field(self):
        extra = self._file("extra.pdf", self.order)
        self.order.approved_quote_attachment_id = extra
        extra.unlink()
        self.assertFalse(self.order.approved_quote_attachment_id)

    def _arch(self, xmlid, view_type):
        view = self.env.ref(f"purchase.{xmlid}")
        arch = self.env["purchase.order"].get_view(view.id, view_type)["arch"]
        return etree.fromstring(arch)

    def test_lists_show_the_approved_quote(self):
        for xmlid in (
            "purchase_order_tree",
            "purchase_order_kpis_tree",
            "purchase_order_view_tree",
        ):
            with self.subTest(xmlid=xmlid):
                arch = self._arch(xmlid, "tree")
                (column,) = arch.xpath("//field[@name='approved_quote_attachment_id']")
                self.assertEqual(column.get("optional"), "show")

    def test_filters_split_the_orders_by_the_approved_quote(self):
        old_order = self.other_order.copy()
        orders = self.order | self.other_order | old_order
        orders.write({"state": "purchase", "date_approve": "2026-12-21 08:00:00"})
        old_order.date_approve = "2026-12-20 08:00:00"
        self.order.approved_quote_attachment_id = self.own_file
        for xmlid in ("view_purchase_order_filter", "purchase_order_view_search"):
            arch = self._arch(xmlid, "search")
            for name, expected in (
                ("approved_quote", self.order),
                ("no_approved_quote", self.other_order),
            ):
                with self.subTest(xmlid=xmlid, name=name):
                    (node,) = arch.xpath(f"//filter[@name='{name}']")
                    domain = [("id", "in", orders.ids), *safe_eval(node.get("domain"))]
                    found = self.env["purchase.order"].search(domain)
                    self.assertEqual(found, expected)

    def test_template_attaches_the_approved_quote(self):
        self.order.approved_quote_attachment_id = self.own_file
        values = self.template.generate_email(self.order.id, ["subject", "body_html"])
        self.assertIn(self.own_file.id, values["attachment_ids"])
        self.assertIn(self.order.name, values["subject"])
        many = self.template.generate_email([self.order.id], ["subject"])
        self.assertIn(self.own_file.id, many[self.order.id]["attachment_ids"])

    def test_template_refuses_an_order_without_a_quote(self):
        with self.assertRaisesRegex(UserError, "no approved quotation"):
            self.template.generate_email(self.order.id, ["subject"])

    def test_template_without_the_checkbox_does_not_attach_it(self):
        self.order.approved_quote_attachment_id = self.own_file
        plain = self.template.copy({"attach_approved_quote": False})
        values = plain.generate_email(self.order.id, ["subject"])
        self.assertNotIn(self.own_file.id, values["attachment_ids"])

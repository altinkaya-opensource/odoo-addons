from lxml import etree

from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestProductVendorList(TransactionCase):
    def test_template_vendor_list_opens_dialog(self):
        """The vendor list of the product template form is not edited in place."""
        view = (
            self.env["product.supplierinfo"]
            .with_context(tree_view_ref="purchase.product_supplierinfo_tree_view2")
            .get_view(view_type="tree")
        )
        self.assertFalse(etree.fromstring(view["arch"]).get("editable"))

from lxml import etree

from odoo.tests import tagged
from odoo.tests.common import TransactionCase, new_test_user


@tagged("post_install", "-at_install")
class TestPaymentView(TransactionCase):
    def test_payment_tags_follow_read_access(self):
        salesperson = new_test_user(
            self.env,
            login="payment_view_sales",
            groups="sales_team.group_sale_salesman",
            password="PaymentViewTest1!",
        )
        accountant = new_test_user(
            self.env,
            login="payment_view_account",
            groups="account.group_account_readonly",
            password="PaymentViewTest1!",
        )
        view = self.env.ref("sale.view_order_form")
        for user in (accountant, salesperson, accountant):
            order_model = self.env["sale.order"].with_user(user)
            arch = etree.fromstring(order_model.get_view(view.id, "form")["arch"])
            can_read = order_model.env["account.payment"].check_access_rights(
                "read", raise_exception=False
            )
            self.assertEqual(bool(arch.xpath("//field[@name='payment_ids']")), can_read)
            self.assertTrue(arch.xpath("//field[@name='payment_status']"))

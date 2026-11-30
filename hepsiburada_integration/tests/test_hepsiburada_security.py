# Copyright 2026 Ahmet Yigit Budak (https://github.com/yibudak)
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

from unittest.mock import patch

from lxml import etree

from odoo.exceptions import AccessError
from odoo.tests.common import new_test_user

from .common import HepsiburadaCommon


class TestHepsiburadaSecurity(HepsiburadaCommon):
    def _create_marketplace_user(self, login):
        user_group = self.env.ref("sales_team.group_sale_salesman") | self.env.ref(
            "marketplace_integration_base.group_marketplace_question"
        )
        return (
            self.env["res.users"]
            .with_context(no_reset_password=True)
            .create(
                {
                    "name": "HB User",
                    "login": login,
                    "groups_id": [(6, 0, user_group.ids)],
                }
            )
        )

    def test_api_client_uses_hidden_credentials_without_exposing_them(self):
        user = self._create_marketplace_user("hb-user@example.test")

        with self.assertRaises(AccessError):
            self.backend.with_user(user).read(["api_username"])
        client = self.backend.with_user(user)._get_api_client()

        self.assertEqual(client.merchant_id, self.backend.merchant_id)

    def test_marketplace_records_are_restricted_by_company(self):
        warehouse_model = type(self.env["stock.warehouse"])
        with patch.object(
            warehouse_model,
            "create",
            return_value=self.env["stock.warehouse"],
        ):
            other_company = self.env["res.company"].create({"name": "Other Company"})
        other_backend = self.backend.copy(
            {
                "name": "Other HB",
                "company_id": other_company.id,
                "merchant_id": "other-merchant",
            }
        )
        own_question = self.env["hepsiburada.question"].create(
            {
                "backend_id": self.backend.id,
                "hb_issue_number": "OWN-QUESTION",
            }
        )
        other_question = self.env["hepsiburada.question"].create(
            {
                "backend_id": other_backend.id,
                "hb_issue_number": "OTHER-QUESTION",
            }
        )
        user = self._create_marketplace_user("hb-company-user@example.test")

        visible_backends = self.env["hepsiburada.backend"].with_user(user).search([])
        visible_questions = self.env["hepsiburada.question"].with_user(user).search([])

        self.assertIn(self.backend, visible_backends)
        self.assertNotIn(other_backend, visible_backends)
        self.assertIn(own_question, visible_questions)
        self.assertNotIn(other_question, visible_questions)

        with self.assertRaises(AccessError):
            other_question.with_user(user).unlink()
        own_question.with_user(user).unlink()
        self.assertFalse(own_question.exists())

    def test_stock_user_opens_marketplace_sale_order(self):
        """Users who read sale orders without the sales groups keep working."""
        partner = self.env["res.partner"].create({"name": "HB Stock User Customer"})
        sale = self.env["sale.order"].create({"partner_id": partner.id})
        self.env["hepsiburada.order"].create(
            {
                "odoo_id": sale.id,
                "backend_id": self.backend.id,
                "hb_order_number": "STOCK-USER",
            }
        )
        user = new_test_user(
            self.env,
            login="hepsiburada-stock-user",
            password="Hepsiburada-Stock-2026!",
            groups="base.group_user,stock.group_stock_user",
        )
        self.assertFalse(user.has_group("sales_team.group_sale_salesman"))
        sale = sale.with_user(user)
        views = sale.get_views([(False, "form")])
        arch = etree.fromstring(views["views"]["form"]["arch"])
        # The web client reads the fields left in the arch after groups apply.
        form_fields = {
            node.get("name")
            for node in arch.iter("field")
            if not any(parent.tag == "field" for parent in node.iterancestors())
        }
        self.assertNotIn("hepsiburada_binding_ids", form_fields)

        self.env.invalidate_all()
        sale.read(list(form_fields))
        self.env.invalidate_all()
        self.assertTrue(sale._is_marketplace_order())

    def test_only_question_answerers_see_questions(self):
        salesperson = new_test_user(
            self.env,
            login="hepsiburada-menu-salesperson",
            password="Hepsiburada-Menu-2026!",
            groups="base.group_user,sales_team.group_sale_salesman_all_leads",
        )
        answerer = new_test_user(
            self.env,
            login="hepsiburada-menu-answerer",
            password="Hepsiburada-Answer-2026!",
            groups="base.group_user,sales_team.group_sale_salesman_all_leads,"
            "marketplace_integration_base.group_marketplace_question",
        )
        marketplace = self.env.ref(
            "marketplace_integration_base.menu_marketplace_root"
        ).id
        root = self.env.ref("hepsiburada_integration.menu_hepsiburada_root").id
        questions = self.env.ref(
            "hepsiburada_integration.menu_hepsiburada_questions"
        ).id
        orders = self.env.ref("hepsiburada_integration.menu_hepsiburada_orders").id
        Menu = self.env["ir.ui.menu"]

        self.assertFalse(
            {marketplace, root, questions, orders}
            & Menu.with_user(salesperson)._visible_menu_ids()
        )
        visible = Menu.with_user(answerer)._visible_menu_ids()
        self.assertIn(marketplace, visible)
        self.assertIn(questions, visible)
        self.assertNotIn(root, visible)
        self.assertNotIn(orders, visible)
        for model in ("hepsiburada.question", "hepsiburada.question.message"):
            with self.assertRaises(AccessError):
                self.env[model].with_user(salesperson).search([])
            self.env[model].with_user(answerer).search([])

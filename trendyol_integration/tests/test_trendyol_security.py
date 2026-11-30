# Copyright 2026 Ahmet Yigit Budak (https://github.com/yibudak)
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

from lxml import etree

from odoo.exceptions import AccessError
from odoo.tests.common import new_test_user

from .common import TrendyolTestCase


class TestTrendyolSecurity(TrendyolTestCase):
    def _create_marketplace_user(self, login):
        return (
            self.env["res.users"]
            .with_context(no_reset_password=True)
            .create(
                {
                    "name": "Trendyol Company User",
                    "login": login,
                    "groups_id": [
                        (
                            6,
                            0,
                            [self.env.ref("sales_team.group_sale_salesman").id],
                        )
                    ],
                }
            )
        )

    def test_claim_line_rule_follows_parent_backend_company(self):
        rule = self.env.ref("trendyol_integration.rule_trendyol_claim_line")
        self.assertEqual(
            rule.domain_force,
            "[('claim_id.backend_id.company_id', 'in', company_ids)]",
        )
        claim = self.env["trendyol.claim"].create(
            {
                "backend_id": self.backend.id,
                "trendyol_claim_id": "CURRENT-COMPANY-CLAIM",
                "line_ids": [(0, 0, {"trendyol_line_id": "CURRENT-LINE"})],
            }
        )
        user = self._create_marketplace_user("trendyol-company-user")

        visible_lines = (
            self.env["trendyol.claim.line"]
            .with_user(user)
            .search([("id", "=", claim.line_ids.id)])
        )

        self.assertEqual(visible_lines, claim.line_ids)

    def test_question_user_can_delete_old_questions(self):
        question = self.env["trendyol.question"].create(
            {
                "backend_id": self.backend.id,
                "trendyol_question_id": "OLD-QUESTION",
                "question_text": "Old question",
            }
        )
        user = new_test_user(
            self.env,
            login="trendyol-question-delete-user",
            password="Trendyol-Question-2026!",
            groups="base.group_user,marketplace_integration_base.group_marketplace_question",
        )

        question.with_user(user).unlink()

        self.assertFalse(question.exists())

    def test_stock_user_opens_marketplace_sale_order(self):
        """Users who read sale orders without the sales groups keep working."""
        sale, _binding = self._create_sale_and_order(package_id="STOCK-USER")
        user = new_test_user(
            self.env,
            login="trendyol-stock-user",
            password="Trendyol-Stock-2026!",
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
        self.assertNotIn("trendyol_binding_ids", form_fields)

        self.env.invalidate_all()
        sale.read(list(form_fields))
        self.env.invalidate_all()
        self.assertTrue(sale._is_marketplace_order())

    def test_salesperson_reads_orders_but_not_credentials(self):
        _sale, binding = self._create_sale_and_order(package_id="SALESPERSON")
        user = new_test_user(
            self.env,
            login="trendyol-salesperson",
            password="Trendyol-Sales-2026!",
            groups="base.group_user,sales_team.group_sale_salesman_all_leads",
        )

        self.assertEqual(
            binding.with_user(user).read(["trendyol_order_number"])[0][
                "trendyol_order_number"
            ],
            "ORDER-SALESPERSON",
        )
        for field_name in ("api_key", "api_secret", "webhook_api_key"):
            with self.assertRaises(AccessError):
                self.backend.with_user(user).read([field_name])
        with self.assertRaises(AccessError):
            binding.with_user(user).write({"trendyol_status": "cancelled"})

    def test_only_question_answerers_see_questions(self):
        salesperson = new_test_user(
            self.env,
            login="trendyol-menu-salesperson",
            password="Trendyol-Menu-2026!",
            groups="base.group_user,sales_team.group_sale_salesman_all_leads",
        )
        answerer = new_test_user(
            self.env,
            login="trendyol-menu-answerer",
            password="Trendyol-Answer-2026!",
            groups="base.group_user,sales_team.group_sale_salesman_all_leads,"
            "marketplace_integration_base.group_marketplace_question",
        )
        marketplace = self.env.ref(
            "marketplace_integration_base.menu_marketplace_root"
        ).id
        root = self.env.ref("trendyol_integration.menu_trendyol_root").id
        questions = self.env.ref("trendyol_integration.menu_trendyol_questions").id
        orders = self.env.ref("trendyol_integration.menu_trendyol_orders").id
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
        with self.assertRaises(AccessError):
            self.env["trendyol.question"].with_user(salesperson).search([])
        self.env["trendyol.question"].with_user(answerer).search([])

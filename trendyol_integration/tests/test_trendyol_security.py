# Copyright 2026 Ahmet Yigit Budak (https://github.com/yibudak)
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

from lxml import etree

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
                            [
                                self.env.ref(
                                    "trendyol_integration.group_trendyol_user"
                                ).id
                            ],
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
        user = self._create_marketplace_user("trendyol-question-delete-user")

        question.with_user(user).unlink()

        self.assertFalse(question.exists())

    def test_salesperson_without_trendyol_group_opens_and_confirms_order(self):
        """Sale order screens and confirmation must not need the Trendyol groups."""
        sale, _binding = self._create_sale_and_order(package_id="NO-GROUP")
        user = new_test_user(
            self.env,
            login="trendyol-no-group-salesperson",
            password="Trendyol-NoGroup-2026!",
            groups="base.group_user,sales_team.group_sale_salesman_all_leads,"
            "stock.group_stock_user",
        )
        self.assertFalse(user.has_group("trendyol_integration.group_trendyol_user"))
        if "ignore_exception" in sale._fields:
            # Database exception rules are user data, not this module's code.
            sale.ignore_exception = True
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
        sale.action_confirm()

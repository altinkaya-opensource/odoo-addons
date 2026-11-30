# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo.tests.common import TransactionCase, new_test_user


class TestSurveySalespersonAccess(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Production makes every internal user a survey user; this test must not.
        cls.env.ref("base.group_user").implied_ids -= cls.env.ref(
            "survey.group_survey_user"
        )
        cls.env["survey.survey"].search([("default_sale_survey", "=", True)]).write(
            {"default_sale_survey": False}
        )
        cls.env["survey.survey"].create(
            {"title": "Sale survey", "default_sale_survey": True}
        )
        cls.user = new_test_user(
            cls.env,
            login="survey-salesperson",
            password="Survey-Salesperson-2026!",
            groups="base.group_user,sales_team.group_sale_salesman",
        )
        partner = cls.env["res.partner"].create({"name": "Survey customer"})
        cls.order = cls.env["sale.order"].create(
            {"partner_id": partner.id, "user_id": cls.user.id}
        )

    def test_salesperson_without_survey_rights(self):
        """A salesperson without survey rights builds the quote's survey link
        and opens the order."""
        self.assertFalse(self.user.has_group("survey.group_survey_user"))
        order = self.order.with_user(self.user)
        self.assertIn("/survey/", order.survey_url)
        # survey_ids has no depends: drop the value cached before the invite.
        order.invalidate_recordset()
        self.assertEqual(order.survey_count, 1)

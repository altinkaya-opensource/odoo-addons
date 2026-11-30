# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl)

from unittest.mock import Mock, patch

from odoo.tests.common import TransactionCase, new_test_user


class TestSurveyUrlShortener(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env["survey.survey"].search([("default_partner_survey", "=", True)]).write(
            {"default_partner_survey": False}
        )
        shortener = cls.env["short.url.yourls"].create(
            {
                "hostname": "https://example.com",
                "username": "user",
                "password": "secret",
            }
        )
        cls.env["survey.survey"].create(
            {
                "title": "Partner survey",
                "default_partner_survey": True,
                "url_shortener_id": shortener.id,
            }
        )
        cls.user = new_test_user(
            cls.env,
            login="survey-shortener-user",
            password="Survey-Shortener-2026!",
            groups="base.group_user,survey.group_survey_manager",
        )
        cls.partner = cls.env["res.partner"].create({"name": "Survey partner"})

    @patch("requests.get")
    def test_short_link_without_settings(self, mock_get):
        """A user outside Settings cannot read the shortener, yet gets the
        short survey link."""
        mock_get.return_value = Mock(
            json=Mock(
                return_value={
                    "status": "success",
                    "shorturl": "https://example.com/abc",
                }
            )
        )
        self.assertFalse(self.user.has_group("base.group_system"))
        partner = self.partner.with_user(self.user)
        self.assertEqual(partner.survey_url, "https://example.com/abc")

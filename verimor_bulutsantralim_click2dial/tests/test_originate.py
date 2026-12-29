# Copyright 2026 Ahmet Yiğit Budak (https://github.com/yibudak)
# License LGPL-3.0 or later (http://www.gnu.org/licenses/lgpl).

from unittest.mock import Mock, patch

from odoo.exceptions import UserError, ValidationError
from odoo.tests.common import TransactionCase

POST = (
    "odoo.addons.verimor_bulutsantralim_click2dial.models"
    ".bulutsantralim_connector.requests.post"
)


class TestOriginate(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.connector = cls.env["bulutsantralim.connector"].create(
            {
                "name": "Test",
                "api_key": "test-key",
                "manual_answer": True,
                "call_timeout": 25,
            }
        )

    def test_call_is_posted_with_the_key_in_the_query(self):
        with patch(POST, return_value=Mock(status_code=200, text="uuid")) as post:
            self.assertTrue(self.connector._start_call_verimor("+903121234567", "101"))
        post.assert_called_once_with(
            "https://api.bulutsantralim.com/originate",
            params={"key": "test-key"},
            json={
                "extension": "101",
                "destination": "+903121234567",
                "manual_answer": True,
                "timeout": 25,
            },
            timeout=10,
        )

    def test_verimor_errors_reach_the_user(self):
        for text, error in (
            ("USER_BUSY", UserError),
            ("extension 101 not found", ValidationError),
        ):
            with (
                self.subTest(text=text),
                patch(POST, return_value=Mock(status_code=400, text=text)),
                self.assertRaises(error),
            ):
                self.connector._start_call_verimor("+903121234567", "101")

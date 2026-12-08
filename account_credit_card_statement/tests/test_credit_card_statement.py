# Copyright 2026 Ahmet Yiğit Budak (https://github.com/yibudak)
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo import Command
from odoo.exceptions import AccessError
from odoo.tests import new_test_user, tagged
from odoo.tests.common import TransactionCase

# Strong enough for a database with a password policy.
PASSWORD = "Card-Test-2026"


@tagged("post_install", "-at_install")
class TestCreditCardStatement(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.statement = cls.env["account.credit.card.statement"].create(
            {
                "name": "Test Card 11/2026",
                "balance_start": 100.0,
                "balance_end_real": 250.0,
                "line_ids": [
                    Command.create(
                        {"date": "2026-11-01", "name": "Payment", "amount": -100.0}
                    ),
                    Command.create(
                        {"date": "2026-11-02", "name": "Purchase", "amount": 250.0}
                    ),
                ],
            }
        )

    def test_balance_follows_the_lines(self):
        self.assertEqual(self.statement.balance_end, 250.0)
        self.assertEqual(self.statement.difference, 0.0)
        self.statement.line_ids[1].amount = 200.0
        self.assertEqual(self.statement.balance_end, 200.0)
        self.assertEqual(self.statement.difference, 50.0)

    def test_billing_reads_and_accountant_writes(self):
        biller = new_test_user(
            self.env,
            login="card_statement_biller",
            password=PASSWORD,
            groups="base.group_user,account.group_account_invoice",
        )
        accountant = new_test_user(
            self.env,
            login="card_statement_accountant",
            password=PASSWORD,
            groups="base.group_user,account.group_account_user",
        )
        employee = new_test_user(
            self.env,
            login="card_statement_employee",
            password=PASSWORD,
            groups="base.group_user",
        )
        self.env.invalidate_all()
        statement = self.statement.with_user(biller)
        self.assertEqual(statement.read(["name"])[0]["name"], "Test Card 11/2026")
        self.assertEqual(len(statement.line_ids.read(["amount"])), 2)
        with self.assertRaises(AccessError):
            statement.write({"name": "Changed"})
        with self.assertRaises(AccessError):
            statement.line_ids.unlink()
        self.statement.with_user(accountant).write({"name": "Changed"})
        self.env.invalidate_all()
        with self.assertRaises(AccessError):
            self.statement.with_user(employee).read(["name"])

# Copyright 2026 Ahmet Yiğit Budak (https://github.com/yibudak)
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo import Command
from odoo.exceptions import AccessError, UserError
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

    def test_a_statement_is_in_the_company_currency(self):
        # Also without a journal, so without a company.
        self.assertFalse(self.statement.company_id)
        self.assertEqual(self.statement.currency_id, self.env.company.currency_id)
        self.assertEqual(
            self.statement.line_ids.currency_id, self.env.company.currency_id
        )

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

    def test_access_is_that_of_the_bank_statement(self):
        """The rights and the rules this module gives are the ones account
        gives on the bank statement and its lines."""

        def own(model, module, records):
            records = self.env[records].search([("model_id.model", "=", model)])
            names = records.get_external_id()
            return records.filtered(
                lambda record: names[record.id].startswith(f"{module}.")
            )

        def rights(model, module):
            return {
                (
                    access.group_id,
                    access.perm_read,
                    access.perm_write,
                    access.perm_create,
                    access.perm_unlink,
                )
                for access in own(model, module, "ir.model.access")
            }

        def rules(model, module):
            return {
                (rule.domain_force, rule["global"], rule.groups)
                for rule in own(model, module, "ir.rule")
            }

        module = "account_credit_card_statement"
        for card, bank in (
            ("account.credit.card.statement", "account.bank.statement"),
            ("account.credit.card.line", "account.bank.statement.line"),
        ):
            self.assertEqual(rights(card, module), rights(bank, "account"))
            self.assertEqual(rules(card, module), rules(bank, "account"))
            self.assertTrue(rules(card, module))


@tagged("post_install", "-at_install")
class TestCreditCardPayments(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        Account = cls.env["account.account"]
        cls.card_account = Account.create(
            {
                "name": "Test Company Cards",
                "code": "CCT309",
                "account_type": "liability_current",
                "reconcile": True,
            }
        )
        payable = Account.create(
            {
                "name": "Test Card Suppliers",
                "code": "CCT320",
                "account_type": "liability_payable",
                "reconcile": True,
            }
        )
        cls.journal = cls.env["account.journal"].create(
            {
                "name": "Test Card",
                "code": "CCT",
                "type": "bank",
                "default_account_id": cls.card_account.id,
            }
        )
        # The payments book straight on the card account.
        methods = (
            cls.journal.inbound_payment_method_line_ids
            | cls.journal.outbound_payment_method_line_ids
        )
        methods.payment_account_id = cls.card_account
        cls.supplier = cls.env["res.partner"].create(
            {"name": "Test Card Supplier", "property_account_payable_id": payable.id}
        )
        cls.statement = cls.env["account.credit.card.statement"].create(
            {
                "name": "Test Card 11/2026",
                "journal_id": cls.journal.id,
                "date": "2026-11-20",
                "line_ids": [
                    Command.create(
                        {"date": "2026-11-01", "name": "Thank you", "amount": -900.0}
                    ),
                    Command.create(
                        {
                            "date": "2026-11-02",
                            "name": "Purchase",
                            "amount": 250.0,
                            "installment_number": 2,
                            "installment_count": 6,
                            "partner_id": cls.supplier.id,
                        }
                    ),
                    Command.create(
                        {
                            "date": "2026-11-03",
                            "name": "Refund",
                            "amount": -40.0,
                            "partner_id": cls.supplier.id,
                        }
                    ),
                ],
            }
        )
        cls.payment_line, cls.purchase_line, cls.refund_line = cls.statement.line_ids

    def test_lines_with_a_supplier_get_a_posted_payment(self):
        self.statement.action_create_payments()
        self.assertFalse(self.payment_line.payment_id)
        purchase = self.purchase_line.payment_id
        self.assertRecordValues(
            purchase,
            [
                {
                    "state": "posted",
                    "payment_type": "outbound",
                    "partner_type": "supplier",
                    "partner_id": self.supplier.id,
                    "amount": 250.0,
                    "journal_id": self.journal.id,
                    "ref": "Purchase 2/6",
                }
            ],
        )
        self.assertEqual(str(purchase.date), "2026-11-02")
        card_line = purchase.line_ids.filtered(
            lambda line: line.account_id == self.card_account
        )
        self.assertEqual(card_line.credit, 250.0)
        refund = self.refund_line.payment_id
        self.assertEqual(refund.payment_type, "inbound")
        self.assertEqual(refund.amount, 40.0)

    def test_an_old_installment_is_paid_on_the_statement_date(self):
        # The bank printed the day of the purchase on the sixth installment.
        self.purchase_line.date = "2026-05-14"
        self.statement.action_create_payments()
        self.assertEqual(str(self.purchase_line.payment_id.date), "2026-11-20")
        self.assertEqual(str(self.refund_line.payment_id.date), "2026-11-03")

    def test_a_second_run_creates_nothing(self):
        self.statement.action_create_payments()
        payments = self.statement.line_ids.payment_id
        self.statement.action_create_payments()
        self.assertEqual(self.statement.line_ids.payment_id, payments)
        self.assertEqual(
            self.env["account.payment"].search_count(
                [("journal_id", "=", self.journal.id)]
            ),
            2,
        )

    def test_payments_need_the_journal(self):
        self.statement.journal_id = False
        with self.assertRaises(UserError):
            self.statement.action_create_payments()

    def test_a_paid_line_stays(self):
        self.statement.action_create_payments()
        with self.assertRaises(UserError):
            self.purchase_line.unlink()
        with self.assertRaises(UserError):
            self.statement.unlink()
        self.payment_line.unlink()

    def test_a_foreign_line_is_paid_in_its_currency(self):
        company_currency = self.env.company.currency_id
        euro = self.env.ref("base.EUR")
        foreign = self.env.ref("base.USD") if company_currency == euro else euro
        foreign.active = True
        self.purchase_line.write(
            {"foreign_currency_id": foreign.id, "amount_currency": 5.0}
        )
        self.refund_line.write(
            {"foreign_currency_id": foreign.id, "amount_currency": -1.0}
        )
        # A debt the statement keeps in the other currency has no amount.
        debt_line = self.payment_line.copy(
            {
                "name": "Foreign debt",
                "amount": 0.0,
                "foreign_currency_id": foreign.id,
                "amount_currency": 7.0,
                "partner_id": self.supplier.id,
            }
        )
        # A currency with no original amount says nothing about the payment.
        plain_line = self.payment_line.copy(
            {
                "name": "No original amount",
                "amount": 30.0,
                "foreign_currency_id": foreign.id,
                "partner_id": self.supplier.id,
            }
        )
        self.statement.action_create_payments()
        self.assertRecordValues(
            (self.purchase_line | self.refund_line | debt_line | plain_line).payment_id,
            [
                {"payment_type": "outbound", "amount": 5.0, "currency_id": foreign.id},
                {"payment_type": "inbound", "amount": 1.0, "currency_id": foreign.id},
                {"payment_type": "outbound", "amount": 7.0, "currency_id": foreign.id},
                {
                    "payment_type": "outbound",
                    "amount": 30.0,
                    "currency_id": company_currency.id,
                },
            ],
        )

    def test_an_archived_currency_is_paid_in_the_company_currency(self):
        company_currency = self.env.company.currency_id
        archived = self.env["res.currency"].create(
            {"name": "CCT", "symbol": "CCT", "active": False}
        )
        self.purchase_line.write(
            {"foreign_currency_id": archived.id, "amount_currency": 5.0}
        )
        self.statement.action_create_payments()
        self.assertRecordValues(
            self.purchase_line.payment_id,
            [{"amount": 250.0, "currency_id": company_currency.id}],
        )

# Copyright 2026 Ahmet Yiğit Budak (https://github.com/yibudak)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo import Command
from odoo.tests import Form, TransactionCase, tagged

RECONCILE_VIEW = "account_reconcile_oca.bank_statement_line_form_reconcile_view"


@tagged("post_install", "-at_install")
class TestReconcileBankCurrency(TransactionCase):
    """The reconcile widget keeps the foreign amount that the bank reported.

    A bank line of 1000 XBC is imported while the rate of the day before is
    still missing, so it is booked at an older rate: 1 XBC = 50. The missing
    rate, 1 XBC = 40, arrives before the line is matched. The matched line has
    to stay 1000 XBC: converting its 50000 back would give 1250 XBC.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        # Only the lines that a test picks itself may be in the widget.
        cls.env["account.reconcile.model"].search([]).active = False
        cls.currency = cls._create_currency("XBC")
        cls.other_currency = cls._create_currency("XOC")
        cls._create_rate(cls.currency, "2026-10-15", 1 / 50, 1 / 48)
        cls._create_rate(cls.other_currency, "2026-10-15", 1 / 10, 1 / 10)
        cls.receivable_account = cls._create_account(
            "REC", "asset_receivable", cls.currency
        )
        cls.other_receivable_account = cls._create_account(
            "OREC", "asset_receivable", cls.other_currency
        )
        cls.company_receivable_account = cls._create_account("CREC", "asset_receivable")
        cls.fee_account = cls._create_account("FEE", "expense")
        cls.suspense_account = cls._create_account("SUSP", "asset_current")
        cls.partner = cls._create_partner(cls.receivable_account)
        cls.statement_line = cls._create_statement_line(1000.0, cls.currency)
        cls.company_statement_line = cls._create_statement_line(2000.0)
        cls._create_rate(cls.currency, "2026-10-16", 1 / 40, 1 / 32)
        # The JavaScript of the widget selects a line through this field.
        cls.env["ir.ui.view"].create(
            {
                "name": "Reconcile bank currency test",
                "model": "account.bank.statement.line",
                "inherit_id": cls.env.ref(RECONCILE_VIEW).id,
                "arch": """
                    <field name="manual_reference" position="attributes">
                        <attribute name="invisible">0</attribute>
                    </field>
                """,
            }
        )

    @classmethod
    def _create_currency(cls, name):
        return cls.env["res.currency"].create(
            {
                "name": name,
                "symbol": name,
                "rounding": 0.0001,
                "active": True,
                "main_rate_field": "rate",
                "second_rate_field": "rate",
            }
        )

    @classmethod
    def _create_rate(cls, currency, date, rate, forex_buying_rate):
        return cls.env["res.currency.rate"].create(
            {
                "name": date,
                "rate": rate,
                "tcmb_forex_buying": forex_buying_rate,
                "currency_id": currency.id,
                "company_id": cls.company.id,
            }
        )

    @classmethod
    def _create_account(cls, code, account_type, currency=None):
        return cls.env["account.account"].create(
            {
                "name": f"Reconcile bank currency {code}",
                "code": f"RBC.{code}",
                "account_type": account_type,
                "reconcile": account_type == "asset_receivable",
                "currency_id": currency and currency.id,
                "company_id": cls.company.id,
            }
        )

    @classmethod
    def _create_partner(cls, receivable_account, rate_field="rate"):
        return cls.env["res.partner"].create(
            {
                "name": f"Customer of {receivable_account.code}",
                "property_account_receivable_id": receivable_account.id,
                "property_rate_field": rate_field,
            }
        )

    @classmethod
    def _create_statement_line(cls, amount, currency=None):
        code = currency.name if currency else "RBC"
        journal = cls.env["account.journal"].create(
            {
                "name": f"Reconcile bank currency {code}",
                "code": code,
                "type": "bank",
                "currency_id": currency and currency.id,
                "default_account_id": cls._create_account(code, "asset_cash").id,
                "suspense_account_id": cls.suspense_account.id,
                "company_id": cls.company.id,
            }
        )
        return cls.env["account.bank.statement.line"].create(
            {
                "date": "2026-10-17",
                "journal_id": journal.id,
                "payment_ref": "Customer receipt",
                "amount": amount,
            }
        )

    def _create_open_receivable(self):
        """An open receivable of 1000 XBC, booked on the day of the bank line
        at the same older rate."""
        move = self.env["account.move"].create(
            {
                "move_type": "entry",
                "date": "2026-10-17",
                "line_ids": [
                    Command.create(
                        {
                            "account_id": self.receivable_account.id,
                            "partner_id": self.partner.id,
                            "currency_id": self.currency.id,
                            "amount_currency": 1000.0,
                            "debit": 50000.0,
                        }
                    ),
                    Command.create(
                        {"account_id": self.fee_account.id, "credit": 50000.0}
                    ),
                ],
            }
        )
        move.action_post()
        return move.line_ids.filtered("partner_id")

    def _widget(self, statement_line=None):
        return Form(statement_line or self.statement_line, view=RECONCILE_VIEW)

    def _select(self, widget, kind):
        """Click the first line of ``kind`` in the widget."""
        widget.manual_reference = next(
            line["reference"]
            for line in widget.reconcile_data_info["data"]
            if line["kind"] == kind
        )

    def _assert_booked(self, account, amount_currency, balance, statement_line=None):
        """Check the line that the match booked on ``account``."""
        statement_line = statement_line or self.statement_line
        line = statement_line.line_ids.filtered(lambda line: line.account_id == account)
        self.assertRecordValues(
            line,
            [
                {
                    "currency_id": statement_line.currency_id.id,
                    "amount_currency": amount_currency,
                    "balance": balance,
                }
            ],
        )

    def test_choosing_the_partner(self):
        with self._widget() as widget:
            self._select(widget, "suspense")
            widget.manual_partner_id = self.partner
            self.assertEqual(widget.manual_account_id, self.receivable_account)
            self.assertTrue(widget.can_reconcile)
        self.statement_line.reconcile_bank_line()

        self._assert_booked(self.receivable_account, -1000.0, -50000.0)

    def test_partner_with_its_own_rate_field(self):
        partner = self._create_partner(self.receivable_account, "tcmb_forex_buying")
        with self._widget() as widget:
            self._select(widget, "suspense")
            widget.manual_partner_id = partner
        self.statement_line.reconcile_bank_line()

        line = self.statement_line.line_ids.filtered(
            lambda line: line.account_id == self.receivable_account
        )
        self.assertEqual(line.amount_currency, -1000.0)

    def test_choosing_the_partner_on_the_bank_side(self):
        with self._widget() as widget:
            self._select(widget, "liquidity")
            widget.manual_partner_id = self.partner
            amounts = [
                line["currency_amount"] for line in widget.reconcile_data_info["data"]
            ]

        self.assertEqual(amounts, [1000.0, -1000.0])

    def test_typed_foreign_amount(self):
        with self._widget() as widget:
            self._select(widget, "suspense")
            widget.manual_partner_id = self.partner
            widget.manual_amount_in_currency = -333.3333
            self._select(widget, "suspense")
            widget.manual_account_id = self.fee_account
        self.statement_line.reconcile_bank_line()

        self._assert_booked(self.receivable_account, -333.3333, -16666.67)
        self._assert_booked(self.fee_account, -666.6667, -33333.33)

    def test_typed_company_amount(self):
        with self._widget() as widget:
            self._select(widget, "suspense")
            widget.manual_partner_id = self.partner
            widget.manual_amount = -20000.0
            self.assertEqual(widget.manual_amount_in_currency, -400.0)
            self._select(widget, "suspense")
            widget.manual_account_id = self.fee_account
        self.statement_line.reconcile_bank_line()

        self._assert_booked(self.receivable_account, -400.0, -20000.0)
        self._assert_booked(self.fee_account, -600.0, -30000.0)

    def test_typed_foreign_amount_of_a_matched_item(self):
        receivable = self._create_open_receivable()
        with self._widget() as widget:
            widget.add_account_move_line_id = receivable
            self._select(widget, "other")
            widget.manual_amount_in_currency = -100.0
            self._select(widget, "suspense")
            widget.manual_account_id = self.fee_account
        self.statement_line.reconcile_bank_line()

        self._assert_booked(self.receivable_account, -100.0, -5000.0)
        self.assertEqual(receivable.amount_residual_currency, 900.0)

    def test_typed_foreign_amount_on_a_company_currency_bank_line(self):
        """10.0201 XBC is 400.80 at the rate of the partner, and 400.80 is
        10.02 XBC: the typed amount must not be derived again."""
        partner = self._create_partner(self.receivable_account, "tcmb_forex_buying")
        with self._widget(self.company_statement_line) as widget:
            self._select(widget, "suspense")
            widget.manual_partner_id = partner
            self._select(widget, "liquidity")
            self._select(widget, "other")
            self.assertEqual(widget.manual_amount_in_currency, -62.5)
            widget.manual_partner_id = self.partner
            self._select(widget, "liquidity")
            self._select(widget, "other")
            self.assertEqual(widget.manual_amount_in_currency, -50.0)
            widget.manual_amount_in_currency = -10.0201
            widget.manual_name = "Partial receipt"
            line = next(
                line
                for line in widget.reconcile_data_info["data"]
                if line["kind"] == "other"
            )

        self.assertEqual((line["currency_amount"], line["amount"]), (-10.0201, -400.8))

    def test_back_from_an_account_in_another_currency(self):
        with self._widget() as widget:
            self._select(widget, "suspense")
            widget.manual_partner_id = self._create_partner(
                self.other_receivable_account
            )
            self._select(widget, "liquidity")
            self._select(widget, "other")
            self.assertEqual(widget.manual_amount_in_currency, -5000.0)
            widget.manual_partner_id = self.partner
        self.statement_line.reconcile_bank_line()

        self._assert_booked(self.receivable_account, -1000.0, -50000.0)

    def test_write_off_button(self):
        model = self.env["account.reconcile.model"].create(
            {
                "name": "Bank fee",
                "rule_type": "writeoff_button",
                "line_ids": [Command.create({"account_id": self.fee_account.id})],
            }
        )
        with self._widget() as widget:
            widget.manual_model_id = model
        self.statement_line.reconcile_bank_line()

        self._assert_booked(self.fee_account, -1000.0, -50000.0)

    def test_company_currency_account_after_a_foreign_one(self):
        """The partner brings its XBC account, and the user picks the one in
        company currency: the 2000 must not become 2000 XBC."""
        with self._widget(self.company_statement_line) as widget:
            self._select(widget, "suspense")
            widget.manual_partner_id = self.partner
            widget.manual_account_id = self.company_receivable_account
        self.company_statement_line.reconcile_bank_line()

        self._assert_booked(
            self.company_receivable_account,
            -2000.0,
            -2000.0,
            self.company_statement_line,
        )

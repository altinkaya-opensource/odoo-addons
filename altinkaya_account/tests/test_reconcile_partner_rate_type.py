from odoo import Command
from odoo.tests import Form, TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestReconcilePartnerRateType(TransactionCase):
    """The bank reconcile widget converts with the partner's rate field.

    A bank line in company currency that settles a foreign-currency receivable
    is converted by the widget. ``res.currency._convert`` reads ``rate_type``
    from the context, so without it the customer was credited at the currency's
    main rate field while the invoices use the partner's Currency Rate Field.
    """

    #: The main rate field of the currency: 1 XRC = 50 in company currency.
    MAIN_RATE = 0.02
    #: The rate field configured on the partner: 1 XRC = 40.
    FOREX_BUYING_RATE = 0.025
    STATEMENT_DATE = "2026-10-17"
    #: ``currency_rate_turkey`` never reads the transaction date itself.
    RATE_DATE = "2026-10-16"

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.currency = cls.env["res.currency"].create(
            {
                "name": "XRC",
                "symbol": "XRC",
                "rounding": 0.01,
                "active": True,
                "main_rate_field": "rate",
                "second_rate_field": "rate",
            }
        )
        cls.env["res.currency.rate"].create(
            {
                "name": cls.RATE_DATE,
                "rate": cls.MAIN_RATE,
                "tcmb_forex_buying": cls.FOREX_BUYING_RATE,
                "currency_id": cls.currency.id,
                "company_id": cls.company.id,
            }
        )
        account = cls.env["account.account"]
        cls.bank_account = account.create(
            {
                "name": "Reconcile rate type bank",
                "code": "RRT.BANK",
                "account_type": "asset_cash",
                "company_id": cls.company.id,
            }
        )
        cls.suspense_account = account.create(
            {
                "name": "Reconcile rate type suspense",
                "code": "RRT.SUSP",
                "account_type": "asset_current",
                "company_id": cls.company.id,
            }
        )
        cls.receivable_account = account.create(
            {
                "name": "Reconcile rate type receivable",
                "code": "RRT.REC",
                "account_type": "asset_receivable",
                "reconcile": True,
                "currency_id": cls.currency.id,
                "company_id": cls.company.id,
            }
        )
        cls.income_account = account.create(
            {
                "name": "Reconcile rate type income",
                "code": "RRT.INC",
                "account_type": "income",
                "company_id": cls.company.id,
            }
        )
        journal = cls.env["account.journal"]
        cls.bank_journal = journal.create(
            {
                "name": "Reconcile rate type bank",
                "code": "RRTBK",
                "type": "bank",
                "default_account_id": cls.bank_account.id,
                "suspense_account_id": cls.suspense_account.id,
                "company_id": cls.company.id,
            }
        )
        cls.misc_journal = journal.create(
            {
                "name": "Reconcile rate type entries",
                "code": "RRTMS",
                "type": "general",
                "company_id": cls.company.id,
            }
        )
        cls.partner = cls.env["res.partner"].create(
            {
                "name": "Partner with a rate field",
                "property_rate_field": "tcmb_forex_buying",
            }
        )
        cls.default_partner = cls.env["res.partner"].create(
            {"name": "Partner with the default rate field"}
        )
        # A bank line of 2000 in company currency, imported without a partner.
        cls.statement_line = cls.env["account.bank.statement.line"].create(
            {
                "date": cls.STATEMENT_DATE,
                "journal_id": cls.bank_journal.id,
                "payment_ref": "Customer receipt in company currency",
                "amount": 2000.0,
            }
        )

    def _manual_counterpart(self, partner, amount=-2000.0):
        """The line the widget builds when the user picks a partner and its
        foreign-currency receivable account for the whole bank amount."""
        widget_line = self.statement_line.new(
            {
                "manual_partner_id": partner.id,
                "manual_account_id": self.receivable_account.id,
                "manual_amount": amount,
            },
            origin=self.statement_line,
        )
        return widget_line._get_manual_reconcile_vals()

    def _foreign_statement_line(self):
        """100 XRC received on a bank account in that currency, booked at 50."""
        bank_account = self.bank_account.copy(
            {"code": "RRT.BANKX", "currency_id": self.currency.id}
        )
        journal = self.bank_journal.copy(
            {
                "code": "RRTBX",
                "currency_id": self.currency.id,
                "default_account_id": bank_account.id,
                "suspense_account_id": self.suspense_account.id,
            }
        )
        return self.env["account.bank.statement.line"].create(
            {
                "date": self.STATEMENT_DATE,
                "journal_id": journal.id,
                "payment_ref": "Customer receipt in foreign currency",
                "amount": 100.0,
            }
        )

    def _receivable_line(self, partner):
        """An open receivable of 100 XRC, worth more than the bank line."""
        move = self.env["account.move"].create(
            {
                "move_type": "entry",
                "journal_id": self.misc_journal.id,
                "date": self.STATEMENT_DATE,
                "line_ids": [
                    Command.create(
                        {
                            "name": "Open receivable",
                            "account_id": self.receivable_account.id,
                            "partner_id": partner.id,
                            "currency_id": self.currency.id,
                            "amount_currency": 100.0,
                            "debit": 4000.0,
                        }
                    ),
                    Command.create(
                        {
                            "name": "Open receivable",
                            "account_id": self.income_account.id,
                            "credit": 4000.0,
                        }
                    ),
                ],
            }
        )
        return move.line_ids.filtered(
            lambda line: line.account_id == self.receivable_account
        )

    def test_manual_counterpart_uses_the_partner_rate_field(self):
        vals = self._manual_counterpart(self.partner)

        self.assertEqual(vals["line_currency_id"], self.currency.id)
        self.assertAlmostEqual(vals["currency_amount"], -50.0, places=2)

    def test_manual_counterpart_default_partner_uses_the_main_rate_field(self):
        vals = self._manual_counterpart(self.default_partner)

        self.assertAlmostEqual(vals["currency_amount"], -40.0, places=2)

    def test_foreign_bank_line_keeps_its_own_amount(self):
        """The bank gave 100 XRC: neither the partner's rate field nor a rate
        that arrived after the import may settle another amount."""
        self.statement_line = self._foreign_statement_line()
        balance = self.statement_line.move_id.line_ids.filtered("debit").debit
        self.assertAlmostEqual(balance, 5000.0, places=2)
        self.env["res.currency.rate"].create(
            {
                "name": self.STATEMENT_DATE,
                "rate": 0.03,
                "tcmb_forex_buying": 0.035,
                "currency_id": self.currency.id,
                "company_id": self.company.id,
            }
        )
        for partner in (self.partner, self.default_partner):
            with self.subTest(partner=partner.name):
                vals = self._manual_counterpart(partner, amount=-balance)
                self.assertEqual(vals["line_currency_id"], self.currency.id)
                self.assertAlmostEqual(vals["currency_amount"], -100.0, places=2)
        vals = self._manual_counterpart(self.partner, amount=-balance / 4)
        self.assertAlmostEqual(vals["currency_amount"], -25.0, places=2)

    def test_typed_foreign_amount_uses_the_rate_of_the_bank_line(self):
        # Form writes visible fields only.
        view = self.env["ir.ui.view"].create(
            {
                "name": "Reconcile form with the manual reference visible",
                "model": "account.bank.statement.line",
                "mode": "primary",
                "inherit_id": self.env.ref(
                    "account_reconcile_oca.bank_statement_line_form_reconcile_view"
                ).id,
                "arch": """
                <field name="manual_reference" position="attributes">
                    <attribute name="invisible">0</attribute>
                </field>
                """,
            }
        )
        statement_line = self._foreign_statement_line()
        statement_line.reconcile_data_info = statement_line._default_reconcile_data()
        suspense = next(
            line
            for line in statement_line.reconcile_data_info["data"]
            if line["kind"] == "suspense"
        )
        with Form(statement_line, view=view) as form:
            form.manual_reference = suspense["reference"]
            form.manual_partner_id = self.partner
            form.manual_account_id = self.receivable_account
            form.manual_amount_in_currency = -60.0
            self.assertAlmostEqual(form.manual_amount, -3000.0, places=2)
            line = next(
                line
                for line in form.reconcile_data_info["data"]
                if line["account_id"][0] == self.receivable_account.id
            )
            self.assertAlmostEqual(line["currency_amount"], -60.0, places=2)
            self.assertAlmostEqual(line["amount"], -3000.0, places=2)

    def test_matched_receivable_uses_the_partner_rate_field(self):
        """Half of the receivable is paid: 2000 buys 50 XRC, not 40."""
        _auxiliary_id, lines = self.statement_line._get_reconcile_line(
            self._receivable_line(self.partner),
            "other",
            is_counterpart=True,
            max_amount=2000.0,
            move=True,
        )

        self.assertEqual(len(lines), 1, "No exchange difference is expected.")
        self.assertAlmostEqual(lines[0]["currency_amount"], -50.0, places=2)
        self.assertAlmostEqual(lines[0]["amount"], -2000.0, places=2)

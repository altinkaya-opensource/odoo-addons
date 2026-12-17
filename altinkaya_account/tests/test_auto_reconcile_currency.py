from datetime import date

from freezegun import freeze_time

from odoo import Command
from odoo.tests.common import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestAutoReconcileCurrency(TransactionCase):
    """A payment is measured in the currency of the invoice it may settle.

    The open amount of a company currency payment used to be compared, as a
    bare figure, with the open amount of a foreign currency invoice. A payment
    worth a few percent of the invoice then counted as a full match and ADVR
    closed the rest (SUPP/2026/0392).
    """

    #: 1 XAR = 50 in company currency.
    RATE = 0.02
    DATE = "2026-10-17"

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.currency = cls.env["res.currency"].create(
            {"name": "XAR", "symbol": "XAR", "rounding": 0.01}
        )
        cls.env["res.currency.rate"].create(
            {
                "name": "2026-01-01",
                "rate": cls.RATE,
                "currency_id": cls.currency.id,
                "company_id": cls.company.id,
            }
        )
        account = cls.env["account.account"]
        cls.receivable = account.create(
            {
                "name": "Auto reconcile receivable",
                "code": "ARC.TEST.RECV",
                "account_type": "asset_receivable",
                "reconcile": True,
                "company_id": cls.company.id,
            }
        )
        cls.revenue = account.search(
            [
                ("company_id", "=", cls.company.id),
                ("account_type", "=", "income"),
                ("deprecated", "=", False),
            ],
            limit=1,
        )
        journal = cls.env["account.journal"]
        cls.sale_journal = journal.search(
            [("company_id", "=", cls.company.id), ("type", "=", "sale")], limit=1
        )
        cls.misc_journal = journal.create(
            {
                "name": "Auto reconcile entries",
                "code": "ARCMS",
                "type": "general",
                "company_id": cls.company.id,
            }
        )
        # Without both records no ADVR is ever created and the tests prove nothing.
        cls.advr_journal = journal.search([("code", "=", "ADVR")], limit=1)
        if not cls.advr_journal:
            cls.advr_journal = journal.create(
                {
                    "name": "Carry forward",
                    "code": "ADVR",
                    "type": "general",
                    "company_id": cls.company.id,
                }
            )
        if not account.search([("code", "=like", "100.D%")], limit=1):
            account.create(
                {
                    "name": "Carry forward",
                    "code": "100.D",
                    "account_type": "asset_current",
                    "company_id": cls.company.id,
                }
            )
        cls.partner = cls.env["res.partner"].create(
            {
                "name": "Auto reconcile currency test",
                "country_id": cls.env.ref("base.tr").id,
                "property_account_receivable_id": cls.receivable.id,
            }
        )

    def _post(self, move):
        # Synthetic moves cannot pass the test DB's e-invoice exception rules.
        self.env.flush_all()
        self.env.cr.execute(
            "UPDATE account_move SET state = 'posted' WHERE id = %s", (move.id,)
        )
        self.env.cr.execute(
            "UPDATE account_move_line SET parent_state = 'posted' WHERE move_id = %s",
            (move.id,),
        )
        self.env.invalidate_all()

    def _create_invoice(self, amount, currency=None, maturity=None, term=None):
        """A posted customer invoice; its open receivable line is returned."""
        if not term and not maturity:
            term = self.env.ref("account.account_payment_term_immediate")
        invoice = self.env["account.move"].create(
            {
                "move_type": "out_invoice",
                "partner_id": self.partner.id,
                "invoice_date": self.DATE,
                "journal_id": self.sale_journal.id,
                "currency_id": (currency or self.currency).id,
                "invoice_date_due": maturity or self.DATE,
                "invoice_payment_term_id": term.id if term else False,
                "invoice_line_ids": [
                    Command.create(
                        {
                            "name": "Auto reconcile test",
                            "account_id": self.revenue.id,
                            "price_unit": amount,
                            "tax_ids": [Command.clear()],
                        }
                    )
                ],
            }
        )
        self._post(invoice)
        return invoice.line_ids.filtered(
            lambda line: line.account_id == self.receivable
        )

    def _create_company_currency_payment(self, amount):
        """A posted receipt in company currency, open on the receivable."""
        move = self.env["account.move"].create(
            {
                "move_type": "entry",
                "journal_id": self.misc_journal.id,
                "date": self.DATE,
                "line_ids": [
                    Command.create(
                        {
                            "name": "Receipt",
                            "account_id": self.receivable.id,
                            "partner_id": self.partner.id,
                            "credit": amount,
                        }
                    ),
                    Command.create(
                        {
                            "name": "Receipt",
                            "account_id": self.revenue.id,
                            "debit": amount,
                        }
                    ),
                ],
            }
        )
        self._post(move)
        return move.line_ids.filtered(lambda line: line.account_id == self.receivable)

    def _advr_lines(self):
        return self.env["account.move.line"].search(
            [
                ("journal_id", "=", self.advr_journal.id),
                ("partner_id", "=", self.partner.id),
                ("account_id", "=", self.receivable.id),
            ]
        )

    def _manual_devir(self, lines):
        """Use the same selection, write-off button and reconcile action as the form."""
        model = self.env["account.reconcile.model"].create(
            {
                "name": "Test manual carry forward",
                "journal_id": self.advr_journal.id,
                "rule_type": "writeoff_button",
                "line_ids": [
                    Command.create(
                        {
                            "account_id": self.env["account.account"]
                            .search([("code", "=like", "100.D%")], limit=1)
                            .id,
                            "amount_type": "percentage",
                            "amount_string": "100",
                        }
                    )
                ],
            }
        )
        widget = (
            self.env["account.account.reconcile"]
            .with_context(active_test=False)
            .search(
                [
                    ("account_id", "=", self.receivable.id),
                    ("partner_id", "=", self.partner.id),
                ],
                limit=1,
            )
        )
        widget.reconcile_data_info = widget._recompute_data({"counterparts": lines.ids})
        widget.manual_model_id = model
        widget._onchange_manual_model_id()
        widget.reconcile()

    def _reconcile_partner(self):
        self.env["account.auto.reconcile"].reconcile_partner(self.partner)
        self.env.invalidate_all()

    def test_small_payment_leaves_the_invoice_open(self):
        """2000 buys 40 XAR: 4% of the invoice, although 2000 > 1000."""
        invoice_line = self._create_invoice(1000.0)
        self._create_company_currency_payment(2000.0)

        self._reconcile_partner()

        self.assertFalse(self._advr_lines())
        self.assertAlmostEqual(invoice_line.amount_residual_currency, 960.0, places=2)
        self.assertEqual(invoice_line.move_id.payment_state, "partial")

    def test_same_figure_in_another_currency_is_not_an_exact_match(self):
        """1000.50 buys 20.01 XAR; it is not 0.50 away from 1000 XAR."""
        invoice_line = self._create_invoice(1000.0)
        self._create_company_currency_payment(1000.50)

        self._reconcile_partner()

        self.assertFalse(self._advr_lines())
        self.assertAlmostEqual(invoice_line.amount_residual_currency, 979.99, places=2)
        self.assertEqual(invoice_line.move_id.payment_state, "partial")

    def test_near_full_payment_still_closes_the_invoice(self):
        """48000 buys 960 XAR: 96%, so ADVR carries the last 40 XAR."""
        invoice_line = self._create_invoice(1000.0)
        self._create_company_currency_payment(48000.0)

        self._reconcile_partner()

        self.assertTrue(invoice_line.reconciled)
        self.assertEqual(invoice_line.move_id.payment_state, "paid")
        advr_line = self._advr_lines().filtered("reconciled")
        self.assertAlmostEqual(advr_line.amount_currency, -40.0, places=2)

    def test_later_receipts_settle_the_open_devir_without_an_invoice(self):
        """A partial payment leaves the same reversal open until the final receipt."""
        invoice = self._create_invoice(1000)
        self._create_company_currency_payment(48000)
        self._reconcile_partner()
        self.assertTrue(invoice.reconciled)
        lines = self._advr_lines()
        opened = lines.filtered(lambda line: not line.reconciled)
        self.assertEqual(opened.amount_residual_currency, 40)

        self._create_company_currency_payment(750)
        self._reconcile_partner()
        self.assertAlmostEqual(opened.amount_residual_currency, 25)
        final = self._create_company_currency_payment(1250)
        self._reconcile_partner()
        self.assertTrue(opened.full_reconcile_id)
        self.assertEqual(opened.full_reconcile_id, final.full_reconcile_id)
        self.assertEqual(self._advr_lines(), lines)
        self.assertFalse(
            self.env["account.auto.reconcile"].reconcile_partner(self.partner)
        )

    def test_previous_credit_and_receipt_pay_the_next_invoice(self):
        """An overpayment carried by the manual form is available to automation."""
        self._manual_devir(self._create_company_currency_payment(40))
        lines = self._advr_lines()
        credit = lines.filtered(lambda line: not line.reconciled)
        self.assertEqual(credit.amount_residual, -40)

        invoice = self._create_invoice(1000, self.company.currency_id)
        receipt = self._create_company_currency_payment(960)
        self._reconcile_partner()
        self.assertTrue(credit.full_reconcile_id)
        self.assertEqual(credit.full_reconcile_id, invoice.full_reconcile_id)
        self.assertEqual(credit.full_reconcile_id, receipt.full_reconcile_id)
        self.assertEqual(self._advr_lines(), lines)

    def test_payment_surplus_settles_the_matching_devir(self):
        """An exact residual match takes precedence over an older, smaller line."""
        currency = self.company.currency_id
        older = self._create_invoice(10, currency, maturity="2026-10-18")
        newer = self._create_invoice(40, currency, maturity="2026-10-25")
        self._manual_devir(older + newer)
        opened = self._advr_lines().filtered(lambda line: not line.reconciled)
        first, second = opened.sorted("date_maturity")
        invoice = self._create_invoice(100, currency)
        payment = self._create_company_currency_payment(140)
        self._reconcile_partner()
        self.assertEqual(first.amount_residual, 10)
        self.assertTrue(second.full_reconcile_id)
        self.assertEqual(second.full_reconcile_id, payment.full_reconcile_id)
        self.assertEqual(second.full_reconcile_id, invoice.full_reconcile_id)

    def test_unmatched_closing_entry_is_not_a_payment(self):
        """Undoing the original match must not turn its closing line into cash."""
        invoice = self._create_invoice(40, self.company.currency_id)
        self._manual_devir(invoice)
        lines = self._advr_lines()
        invoice.remove_move_reconcile()
        self.assertFalse(lines.filtered("reconciled"))

        self._reconcile_partner()
        self.assertFalse((invoice + lines).matched_credit_ids)
        self.assertEqual(self._advr_lines(), lines)

    def test_small_payment_does_not_cover_several_invoices(self):
        """1850 buys 37 XAR: it cannot cover invoices of 1000 and 800 XAR."""
        invoice_line = self._create_invoice(1000.0)
        other_line = self._create_invoice(800.0)
        self._create_company_currency_payment(1850.0)

        reconciled = self.env[
            "account.auto.reconcile"
        ]._try_one_payment_to_many_invoices(invoice_line.move_id, invoice_line)

        self.assertFalse(reconciled)
        self.assertFalse((invoice_line + other_line).matched_credit_ids)

    def test_foreign_invoice_is_weighed_in_company_currency(self):
        """After a 10000 invoice, 1000 is left: not enough for 1000 XAR."""
        invoice_line = self._create_invoice(10000.0, self.company.currency_id)
        foreign_line = self._create_invoice(1000.0)
        self._create_company_currency_payment(11000.0)

        reconciled = self.env[
            "account.auto.reconcile"
        ]._try_one_payment_to_many_invoices(invoice_line.move_id, invoice_line)

        self.assertTrue(reconciled)
        self.assertTrue(invoice_line.reconciled)
        self.assertFalse(foreign_line.matched_credit_ids)

    def test_foreign_instalments_reopen_in_one_reversal(self):
        """A 96% payment leaves two distinct, dated residuals in both currencies."""
        term = self.env["account.payment.term"].create(
            {
                "name": "ADVR instalments",
                "line_ids": [
                    Command.create({"value": "percent", "value_amount": 95, "days": 0}),
                    Command.create({"value": "percent", "value_amount": 3, "days": 10}),
                    Command.create({"value": "balance", "days": 20}),
                ],
            }
        )
        invoice_lines = self._create_invoice(1000, term=term)
        self._create_company_currency_payment(48000)

        self._reconcile_partner()

        self.assertTrue(all(invoice_lines.mapped("reconciled")))
        lines = self._advr_lines()
        closing = lines.filtered("reconciled")
        opened = lines - closing
        self.assertEqual(len(opened.move_id), 1)
        self.assertEqual(opened.move_id.reversed_entry_id, closing.move_id)
        self.assertEqual(opened.currency_id, self.currency)
        self.assertEqual(
            [
                (line.date_maturity, line.balance, line.amount_currency)
                for line in opened.sorted("date_maturity")
            ],
            [(date(2026, 10, 27), 1000.0, 20.0), (date(2026, 11, 6), 1000.0, 20.0)],
        )

    def test_manual_devir_preserves_the_aged_receivable(self):
        """After the receipt, only the unpaid amounts keep their original dates."""
        self.DATE = "2025-09-01"
        currency = self.company.currency_id
        lines = self._create_company_currency_payment(300)
        for amount, maturity in (
            (1300, "2025-09-18"),
            (240.75, "2025-09-18"),
            (700.25, "2025-09-21"),
            (8210.43, "2025-11-02"),
        ):
            lines |= self._create_invoice(amount, currency=currency, maturity=maturity)
        with freeze_time("2025-10-09"):
            self._manual_devir(lines)
            transferred = self._advr_lines()
            closing = transferred.filtered("reconciled")
            opened = transferred - closing
            self.assertTrue(all(lines.mapped("reconciled")))
            self.assertEqual(len(opened.move_id), 1)
            self.assertEqual(opened.move_id.reversed_entry_id, closing.move_id)
            self.assertEqual(
                [
                    (line.date_maturity, line.amount_residual)
                    for line in opened.sorted("date_maturity")
                ],
                [
                    (date(2025, 9, 18), 1240.75),
                    (date(2025, 9, 21), 700.25),
                    (date(2025, 11, 2), 8210.43),
                ],
            )
            _, overdue_domain = self.partner._get_field_risk_model_domain(
                "risk_invoice_unpaid"
            )
            self.assertAlmostEqual(
                sum(opened.filtered_domain(overdue_domain).mapped("amount_residual")),
                1941.00,
            )

    def test_manual_foreign_devir_uses_its_booked_rate(self):
        """A later FX rate splits both booked amounts without another conversion."""
        self.receivable.currency_id = self.currency
        self.env["res.currency.rate"].create(
            {
                "name": "2026-11-01",
                "rate": 0.03,
                "currency_id": self.currency.id,
                "company_id": self.company.id,
            }
        )
        lines = self._create_invoice(15.01, maturity="2026-10-24")
        lines |= self._create_invoice(1.01, maturity="2026-12-20")
        with freeze_time("2026-11-18"):
            self._manual_devir(lines)

        opened = self._advr_lines().filtered(lambda l: not l.reconciled)
        self.assertTrue(all(lines.mapped("reconciled")))
        self.assertEqual(opened.currency_id, self.currency)
        self.assertEqual(
            [
                (l.date_maturity, l.amount_residual, l.amount_residual_currency)
                for l in opened.sorted("date_maturity")
            ],
            [(date(2026, 10, 24), 500.33, 15.01), (date(2026, 12, 20), 33.67, 1.01)],
        )

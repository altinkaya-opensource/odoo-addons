# Copyright 2026 Ahmet Yiğit Budak (https://github.com/yibudak)
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError


class AccountCreditCardLine(models.Model):
    """One transaction of a credit card statement."""

    _name = "account.credit.card.line"
    _description = "Credit Card Statement Line"
    _order = "statement_id, sequence, id"

    statement_id = fields.Many2one(
        "account.credit.card.statement",
        required=True,
        index=True,
        ondelete="cascade",
    )
    company_id = fields.Many2one(related="statement_id.company_id", store=True)
    sequence = fields.Integer(default=10)
    date = fields.Date(required=True)
    name = fields.Char("Description", required=True)
    currency_id = fields.Many2one(related="statement_id.currency_id")
    amount = fields.Monetary(
        help="In the statement currency. A purchase is positive; a payment or a "
        "refund is negative.",
    )
    foreign_currency_id = fields.Many2one("res.currency")
    amount_currency = fields.Monetary(
        "Amount in Currency",
        currency_field="foreign_currency_id",
        help="The original amount of a purchase made in another currency.",
    )
    installment_number = fields.Integer(
        "Installment", help="Which installment this line is, e.g. 3 of 6."
    )
    installment_count = fields.Integer(
        "Installments", help="How many installments the purchase has."
    )
    card_number = fields.Char(
        help="The card of this transaction as the statement prints it, when "
        "one statement lists several cards.",
    )
    partner_id = fields.Many2one(
        "res.partner",
        "Supplier",
        help="The supplier of the purchase or the refund. A line with a "
        "supplier gets a payment; a line without one gets none.",
    )
    payment_id = fields.Many2one(
        "account.payment",
        readonly=True,
        copy=False,
        help="The payment created from this line.",
    )

    @api.ondelete(at_uninstall=False)
    def _unlink_except_paid(self):
        # A line deleted with its payment left behind gets a second payment
        # when the statement is entered again.
        paid = self.filtered("payment_id")[:1]
        if paid:
            raise UserError(
                _(
                    "The line %(line)s has the payment %(payment)s: delete "
                    "the payment first.",
                    line=paid.name,
                    payment=paid.payment_id.display_name,
                )
            )

    def _payment_values(self):
        """The supplier payment of the line: a purchase is money sent, a
        refund is money received."""
        self.ensure_one()
        statement = self.statement_id
        ref = self.name
        if self.installment_count:
            ref = f"{ref} {self.installment_number}/{self.installment_count}"
        # Some banks print the day of the purchase on every installment, months
        # back: the payment belongs to the period of the statement.
        date = self.date
        if statement.date and date < statement.date - relativedelta(months=1):
            date = statement.date
        return {
            "payment_type": "outbound" if self.amount > 0 else "inbound",
            "partner_type": "supplier",
            "partner_id": self.partner_id.id,
            "amount": abs(self.amount),
            "currency_id": statement.currency_id.id,
            "date": date,
            "journal_id": statement.journal_id.id,
            "ref": ref,
        }

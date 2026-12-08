# Copyright 2026 Ahmet Yiğit Budak (https://github.com/yibudak)
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo import fields, models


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

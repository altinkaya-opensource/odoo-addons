# Copyright 2026 Ahmet Yiğit Budak (https://github.com/yibudak)
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo import api, fields, models


class AccountCreditCardStatement(models.Model):
    """A credit card statement as the bank sent it: its PDF and its lines.

    It is a plain record of the statement. It makes no journal entry and
    reconciles nothing.
    """

    _name = "account.credit.card.statement"
    _description = "Credit Card Statement"
    _inherit = ["mail.thread"]
    _order = "date desc, id desc"

    name = fields.Char(required=True, tracking=True)
    pdf_file = fields.Binary("Statement PDF", attachment=True)
    pdf_filename = fields.Char("PDF File Name")
    journal_id = fields.Many2one("account.journal", tracking=True)
    card_number = fields.Char(help="The card number as the statement prints it.")
    date = fields.Date("Statement Date", tracking=True)
    date_due = fields.Date("Due Date", tracking=True)
    currency_id = fields.Many2one(
        "res.currency",
        required=True,
        default=lambda self: self.env.company.currency_id,
    )
    balance_start = fields.Monetary(
        "Previous Balance",
        tracking=True,
        help="The debt carried over from the previous statement.",
    )
    balance_end_real = fields.Monetary(
        "Statement Balance",
        tracking=True,
        help="The debt of the period as the statement prints it.",
    )
    balance_end = fields.Monetary(
        "Computed Balance",
        compute="_compute_balance_end",
        store=True,
        help="The previous balance plus the lines.",
    )
    difference = fields.Monetary(
        compute="_compute_balance_end",
        store=True,
        help="The statement balance minus the computed balance. Zero when the "
        "lines add up to the statement.",
    )
    line_ids = fields.One2many(
        "account.credit.card.line", "statement_id", string="Lines"
    )

    @api.depends("balance_start", "balance_end_real", "line_ids.amount")
    def _compute_balance_end(self):
        for statement in self:
            statement.balance_end = statement.balance_start + sum(
                statement.line_ids.mapped("amount")
            )
            statement.difference = statement.balance_end_real - statement.balance_end

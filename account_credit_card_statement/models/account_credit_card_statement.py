# Copyright 2026 Ahmet Yiğit Budak (https://github.com/yibudak)
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo import _, api, fields, models
from odoo.exceptions import UserError


class AccountCreditCardStatement(models.Model):
    """A credit card statement as the bank sent it: its PDF and its lines.

    A line that has a supplier becomes a supplier payment in the journal of
    the statement. The statement itself makes no journal entry and reconciles
    nothing.
    """

    _name = "account.credit.card.statement"
    _description = "Credit Card Statement"
    _inherit = ["mail.thread"]
    _order = "date desc, id desc"

    name = fields.Char(required=True, tracking=True)
    pdf_file = fields.Binary("Statement PDF", attachment=True)
    pdf_filename = fields.Char("PDF File Name")
    journal_id = fields.Many2one(
        "account.journal",
        domain=[("type", "in", ("bank", "cash"))],
        tracking=True,
        help="The journal of the card: the payments of the lines are created in it.",
    )
    company_id = fields.Many2one(
        "res.company", related="journal_id.company_id", store=True
    )
    card_number = fields.Char(help="The card number as the statement prints it.")
    date = fields.Date("Statement Date", tracking=True)
    date_due = fields.Date("Due Date", tracking=True)
    currency_id = fields.Many2one(
        "res.currency",
        compute="_compute_currency_id",
        help="The company currency: the balances and the amounts of the lines "
        "are in it. A statement has no currency of its own.",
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

    @api.depends("company_id")
    @api.depends_context("company")
    def _compute_currency_id(self):
        for statement in self:
            company = statement.company_id or self.env.company
            statement.currency_id = company.currency_id

    @api.depends("balance_start", "balance_end_real", "line_ids.amount")
    def _compute_balance_end(self):
        for statement in self:
            statement.balance_end = statement.balance_start + sum(
                statement.line_ids.mapped("amount")
            )
            statement.difference = statement.balance_end_real - statement.balance_end

    @api.ondelete(at_uninstall=False)
    def _unlink_except_paid(self):
        # The lines go with the statement in the database, past their own check.
        self.line_ids._unlink_except_paid()

    def action_create_payments(self):
        """Create and post the payment of every line that has a supplier and
        no payment yet."""
        self.ensure_one()
        lines = self.line_ids.filtered(
            lambda line: (
                line.partner_id and not line.payment_id and line._payment_amount()[0]
            )
        )
        if not lines:
            return
        if not self.journal_id:
            raise UserError(
                _("Set the journal of %s to create its payments.", self.display_name)
            )
        payments = self.env["account.payment"].create(
            [line._payment_values() for line in lines]
        )
        payments.action_post()
        for line, payment in zip(lines, payments, strict=True):
            line.payment_id = payment

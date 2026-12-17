from odoo import _, fields, models
from odoo.exceptions import UserError

from ..models.account_move_line import CURRENCY_DIFFERENCE_JOURNAL_CODES


class AccountMoveLineChangeAccount(models.TransientModel):
    _name = "account.move.line.change.account"
    _description = "Change the Account of Journal Items"

    line_ids = fields.Many2many(
        "account.move.line",
        string="Journal Items",
        default=lambda self: self.env.context.get("active_ids"),
    )
    account_id = fields.Many2one(
        "account.account",
        string="New Account",
        required=True,
        domain=[("deprecated", "=", False)],
    )

    def action_change_account(self):
        """Move the selected journal items to the new account atomically.

        The write runs the checks Odoo applies to posted entries (lock dates,
        reconciliation, hashed entries, allowed journals) and recomputes the
        line currency from the new account, so the change is all or nothing.
        A receivable can be moved to a payable account and back. Draft and
        posted entries migrated out of balance must keep their original totals.
        """
        self.ensure_one()
        self.check_access_rights("write")
        self.check_access_rule("write")
        # Items already on the new account are left as they are.
        lines = self.line_ids.filtered(lambda line: line.account_id != self.account_id)
        reconciled = lines.filtered(
            lambda line: line.matched_debit_ids or line.matched_credit_ids
        )
        if reconciled:
            raise UserError(
                _(
                    "Unreconcile these entries before changing their account:\n"
                    "%(moves)s",
                    moves="\n".join(reconciled.move_id.mapped("name")),
                )
            )
        # An invoice keeps all its lines in its own currency; a foreign-currency
        # account would relabel the amounts. Currency-difference documents are
        # TRY by design and keep a zero foreign amount.
        account_currency = self.account_id.currency_id
        mismatched = lines.filtered(
            lambda line: (
                account_currency
                and line.move_id.is_invoice(include_receipts=True)
                and line.journal_id.code not in CURRENCY_DIFFERENCE_JOURNAL_CODES
                and line.move_id.currency_id != account_currency
            )
        )
        if mismatched:
            raise UserError(
                _(
                    "%(account)s is kept in %(currency)s, but these invoices are "
                    "in another currency:\n%(moves)s",
                    account=self.account_id.display_name,
                    currency=account_currency.name,
                    moves="\n".join(mismatched.move_id.mapped("name")),
                )
            )
        self._change_line_accounts(
            lines.with_context(skip_payable_receivable_check=True)
        )
        return {"type": "ir.actions.act_window_close"}

    def _change_line_accounts(self, lines):
        """Isolate already unbalanced entries from invoices and other selected moves."""
        entries = lines.move_id.filtered(
            lambda move: move.move_type == "entry" and move.state in ("draft", "posted")
        )
        before = entries._get_unbalanced_moves({"records": entries})
        values = {"account_id": self.account_id.id}
        if before:
            move_ids = {row[0] for row in before}
            legacy = lines.filtered(
                lambda line: line.move_id.id in move_ids
            ).with_context(check_move_validity=False, skip_invoice_sync=True)
            legacy.write(values)
            # A currency recompute can write the move again at transaction flush.
            # Finish it here, before comparing the original debit and credit totals.
            legacy.flush_recordset()
            legacy.move_id.flush_recordset()
            after = legacy.move_id._get_unbalanced_moves({"records": legacy.move_id})
            if set(before) != set(after):
                raise UserError(
                    _("Changing the account must preserve the debit and credit totals.")
                )
            lines -= legacy
        terms = lines.filtered(
            lambda line: (
                line.parent_state == "posted" and line.display_type == "payment_term"
            )
        )
        if terms:
            self._change_posted_terms(terms)
            lines -= terms
        if lines:
            lines.write(values)

    def _change_posted_terms(self, terms):
        """Keep the booked amounts and maturities instead of rebuilding the invoice."""
        terms = terms.with_context(skip_invoice_sync=True)
        currency = self.account_id.currency_id
        converted = terms.filtered(
            lambda line: line.currency_id != (currency or line.move_id.currency_id)
        )
        # Recomputing the move's rate also recomputes amount_currency on every
        # invoice line, including migrated lines with a zero foreign amount.
        unchanged = terms.move_id.line_ids - converted
        with self.env.protecting([terms._fields["amount_currency"]], unchanged):
            terms.write({"account_id": self.account_id.id})
            terms.flush_recordset()
            terms.move_id.flush_recordset()

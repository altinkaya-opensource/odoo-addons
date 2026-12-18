# Copyright (C) 2025 Ahmet Yigit Budak (https://github.com/yibudak)
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as
# published by the Free Software Foundation, either version 3 of the
# License, or (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.
import logging
from collections import defaultdict

from odoo import Command, fields, models

from .account_move_line import CURRENCY_DIFFERENCE_JOURNAL_CODES

_logger = logging.getLogger(__name__)

RECONCILE_FROM_DATE = "2025-01-01"
CURRENCY_DIFF_JOURNALS = ("KRDGR", "KRFRK") + CURRENCY_DIFFERENCE_JOURNAL_CODES
INVOICE_TYPES = ("out_invoice", "out_refund", "in_invoice", "in_refund")
RESIDUAL_TOLERANCE = 1.0


class AccountAutoReconcile(models.AbstractModel):
    _name = "account.auto.reconcile"
    _description = "Account Auto Reconcile"

    def _cron_try_auto_reconcile_move_lines(self):
        """Match a single snapshot so a new ADVR cannot be used again in this run."""
        self._reconcile_lines(self._get_open_lines())

    def reconcile_partner(self, partner):
        """Run the scheduled job's rules for a single commercial partner."""
        partner.ensure_one()
        lines = self._get_open_lines(partner.commercial_partner_id)
        return bool(self._reconcile_lines(lines))

    def _get_open_lines(self, partner=None, date_from=RECONCILE_FROM_DATE):
        """Keep the line partner: manual carry-forwards may have no header partner."""
        domain = self._get_open_line_domain() + [("date", ">=", date_from)]
        if partner:
            domain.append(("partner_id", "=", partner.id))
        return self.env["account.move.line"].search(domain, order="date, id")

    def _get_open_line_domain(self):
        """Marketplace addons extend this domain to reserve commission payments."""
        return [
            ("parent_state", "=", "posted"),
            ("account_type", "in", ("asset_receivable", "liability_payable")),
            ("partner_id", "!=", False),
            ("reconciled", "=", False),
            ("journal_id.code", "not in", CURRENCY_DIFF_JOURNALS),
            "|",
            ("amount_residual", "!=", 0),
            ("amount_residual_currency", "!=", 0),
            "|",
            ("journal_id.code", "!=", "ADVR"),
            ("move_id.reversed_entry_id", "!=", False),
            "|",
            ("move_id.move_type", "=", "entry"),
            "&",
            ("move_id.move_type", "in", INVOICE_TYPES),
            ("move_id.payment_state", "in", ("not_paid", "partial")),
        ]

    def _reconcile_lines(self, lines, create_devir=True):
        """Partition once by partner and account, returning only matched partners."""
        groups = defaultdict(list)
        for line in lines:
            groups[line.partner_id, line.account_id].append(line.id)

        matched = set()
        for (partner, account), ids in groups.items():
            if len(ids) < 2:
                continue
            group = lines.browse(ids)
            debit_lines = group.filtered(
                lambda line: (line.amount_residual or line.amount_residual_currency) > 0
            )
            credit_lines = group - debit_lines
            if not debit_lines or not credit_lines:
                continue

            # A failed payment must not be reused against a newer invoice in
            # this account. Other accounts can continue in the same cron run.
            try:
                with self.env.cr.savepoint():
                    changed = self._reconcile_account(
                        group, debit_lines, credit_lines, create_devir
                    )
                if changed:
                    matched.add(partner.id)
            except Exception:
                _logger.exception(
                    "Auto-reconcile rolled back partner %s, account %s",
                    partner.id,
                    account.id,
                )

        _logger.info(
            "Auto-reconcile: %d open lines, %d partner accounts, %d partners matched",
            len(lines),
            len(groups),
            len(matched),
        )
        return self.env["res.partner"].browse(sorted(matched))

    def _reconcile_account(self, lines, debit_lines, credit_lines, create_devir):
        """Match oldest first in Turkey and exact invoices first elsewhere."""
        invoices = defaultdict(list)
        carried = []
        for line in lines:
            if line.journal_id.code == "ADVR":
                carried.append(line)
            elif line.move_id.move_type in INVOICE_TYPES:
                key = (line.move_id, line in debit_lines)
                invoices[key].append(line.id)

        bills = [lines.browse(ids) for ids in invoices.values()]
        if lines.partner_id.commercial_partner_id.country_id.code == "TR":
            # An earlier maturity is the age retained by a prior carry-forward.
            ordered = sorted(bills + carried, key=self._fifo_key)
            debit_lines = debit_lines.sorted(key=self._fifo_key)
            credit_lines = credit_lines.sorted(key=self._fifo_key)
            passes = [(ordered, False)]
        else:
            # Reserve exact invoice amounts across the whole account first.
            # Only leftover payments can then settle a previous carry-forward.
            passes = [(bills, True), (bills, False), (carried, True), (carried, False)]

        matched = False
        for targets, exact_only in passes:
            for target in targets:
                opened = target.filtered(lambda line: not line.reconciled)
                if not opened:
                    continue
                opposite = credit_lines if opened[0] in debit_lines else debit_lines
                if self._match_target(opened, opposite, exact_only, create_devir):
                    matched = True
        return matched

    def _fifo_key(self, lines):
        """Use accounting date and a stable tie-breaker for domestic FIFO."""
        line = lines[0]
        date = line.date
        if line.journal_id.code == "ADVR" and line.date_maturity:
            date = min(date, line.date_maturity)
        return date, line.id

    def _open_amount(self, line, currency):
        """Value the open line in the target currency, using its own booking date."""
        if currency == line.company_currency_id:
            return abs(line.amount_residual)
        if currency == line.currency_id:
            return abs(line.amount_residual_currency)
        return line.company_currency_id._convert(
            abs(line.amount_residual), currency, line.company_id, line.date
        )

    def _select_payments(self, target, opposite, amount, currency, exact_only):
        """Select an exact counterpart or the oldest available open amounts."""
        selected = []
        total = 0.0
        carried = target.journal_id.code == "ADVR"
        for line in opposite:
            if line.reconciled or line.move_id == target.move_id:
                continue
            if carried and (
                line.move_id.move_type != "entry" or line.journal_id.code == "ADVR"
            ):
                continue
            value = self._open_amount(line, currency)
            if currency.is_zero(value):
                continue
            if exact_only:
                if currency.compare_amounts(value, amount) == 0:
                    return line
                continue
            selected.append(line.id)
            total += value
            if currency.compare_amounts(total, amount) >= 0:
                break
        return opposite.browse(selected)

    def _match_target(self, target, opposite, exact_only, create_devir):
        """Use actual residuals after Odoo allocates the payment across terms."""
        carried = target.journal_id.code == "ADVR"
        currency = target.currency_id if carried else target.move_id.currency_id
        amount = sum(self._open_amount(line, currency) for line in target)
        if currency.is_zero(amount):
            return False
        payments = self._select_payments(target, opposite, amount, currency, exact_only)
        if not payments:
            return False
        result = (target + payments).reconcile()
        if not result.get("partials"):
            return False

        # Use what Odoo actually settled, including conversion and rounding.
        remaining = sum(self._open_amount(line, currency) for line in target)
        if (
            create_devir
            and not carried
            and 0 < remaining < amount
            and currency.compare_amounts(remaining, RESIDUAL_TOLERANCE) <= 0
        ):
            self._create_advr_for_residual_invoice_lines(target)
        _logger.debug(
            "Auto-reconcile %s: lines %s against %s, %s %s outstanding before ADVR",
            "exact" if exact_only else "FIFO",
            target.ids,
            payments.ids,
            remaining,
            currency.name,
        )
        return True

    def _create_advr_for_residual_invoice_lines(self, pay_term_lines):
        """Carry a customer's remaining instalments in one entry and its reversal."""
        remaining = pay_term_lines.filtered(
            lambda line: (
                not line.reconciled
                and not line.company_currency_id.is_zero(line.amount_residual)
            )
        )
        if not remaining:
            return

        journal = self.env["account.journal"].search([("code", "=", "ADVR")], limit=1)
        devir_account = self.env["account.account"].search(
            [("code", "=like", "100.D%")], limit=1
        )
        if not journal or not devir_account:
            _logger.warning("ADVR journal or 100.D account not found")
            return

        if remaining.account_id.account_type == "asset_receivable":
            self._create_advr_for_lines(remaining, journal, devir_account)
        else:
            # Supplier reconciliation keeps its individual entries.
            for line in remaining:
                self._create_advr_for_lines(line, journal, devir_account)

    def _create_advr_for_lines(self, lines, journal, devir_account):
        """Book both currencies of each residual and reconcile only its source group."""
        groups = {}
        for line in lines:
            maturity = False
            if line.account_type == "asset_receivable":
                maturity = line.date_maturity or line.date
            key = (
                line.account_id,
                line.currency_id,
                maturity,
                line.amount_residual > 0,
            )
            groups.setdefault(key, []).append(line.id)

        commands = []
        for (account, currency, maturity, _is_debit), source_ids in groups.items():
            sources = lines.browse(source_ids)
            balance = sum(sources.mapped("amount_residual"))
            amount_currency = sum(sources.mapped("amount_residual_currency"))
            label = ", ".join([name or "/" for name in sources.move_id.mapped("name")])
            values = {
                "partner_id": lines.partner_id.id,
                "currency_id": currency.id,
                "name": f"ADVR - {label}",
            }
            commands.extend(
                [
                    Command.create(
                        dict(
                            values,
                            account_id=account.id,
                            balance=-balance,
                            amount_currency=-amount_currency,
                            date_maturity=maturity,
                        )
                    ),
                    Command.create(
                        dict(
                            values,
                            account_id=devir_account.id,
                            balance=balance,
                            amount_currency=amount_currency,
                        )
                    ),
                ]
            )

        names = ", ".join([name or "/" for name in lines.move_id.mapped("name")])
        move = self.env["account.move"].create(
            {
                "move_type": "entry",
                "journal_id": journal.id,
                "date": fields.Date.today(),
                "ref": f"ADVR - {names}",
                "partner_id": lines.partner_id.id,
                "line_ids": commands,
            }
        )
        move.action_post()
        reversal = move._reverse_moves(
            [{"date": move.date, "ref": f"ADVR REV - {names}"}], cancel=False
        )
        reversal.filtered(lambda m: m.state == "draft").action_post()
        for closing_line in move.line_ids.filtered(
            lambda l: l.account_id != devir_account
        ):
            key = (
                closing_line.account_id,
                closing_line.currency_id,
                closing_line.date_maturity,
                closing_line.balance < 0,
            )
            sources = lines.browse(groups[key])
            (sources + closing_line).with_context(
                no_exchange_difference=True
            ).reconcile()
        _logger.info("Created %s for %s", move.name, names)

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

_logger = logging.getLogger(__name__)

CURRENCY_DIFF_JOURNALS = ("KRDGR", "KRFRK", "KFARK")
RECONCILE_FROM_DATE = "2025-01-01"
RESIDUAL_TOLERANCE = 1.0  # Max 1 unit difference for exact match ADVR
MATCH_THRESHOLD = 0.90  # 90% match required for N:1 and 1:N scenarios


class AccountAutoReconcile(models.AbstractModel):
    _name = "account.auto.reconcile"
    _description = "Account Auto Reconcile"

    # ==========================================
    # HELPER METHODS
    # ==========================================

    def _get_payment_lines_domain(self, move, pay_term_account_ids):
        """Find invoice counterparts, or remaining payments for the ADVR pass."""
        domain = [
            ("account_id", "in", pay_term_account_ids),
            ("parent_state", "=", "posted"),
            ("reconciled", "=", False),
            ("journal_id.code", "not in", CURRENCY_DIFF_JOURNALS),
            ("date", ">=", RECONCILE_FROM_DATE),
            "|",
            ("amount_residual", "!=", 0.0),
            ("amount_residual_currency", "!=", 0.0),
        ]

        if not move:
            return domain + [
                ("move_id.move_type", "=", "entry"),
                ("journal_id.code", "!=", "ADVR"),
            ]

        # Only the reversal brings an open balance into the next reconciliation.
        return domain + [
            ("partner_id", "=", move.commercial_partner_id.id),
            ("id", "not in", move.line_ids.ids),
            ("balance", "<" if move.is_inbound() else ">", 0.0),
            "|",
            ("journal_id.code", "!=", "ADVR"),
            ("move_id.reversed_entry_id", "!=", False),
        ]

    def _get_payment_amount(self, payment_line, move):
        """Open amount of a payment line in the currency of the invoice.

        A line in another currency is converted from its company currency
        residual at its own date: the rate the reconciliation applies to a
        company currency payment of a foreign currency invoice.
        """
        if payment_line.currency_id == move.currency_id:
            return abs(payment_line.amount_residual_currency)
        return move.company_currency_id._convert(
            abs(payment_line.amount_residual),
            move.currency_id,
            move.company_id,
            payment_line.date,
        )

    def _find_invoices_for_payment(
        self, payment_line, current_move, account, currency=None
    ):
        """Find other invoices that could be covered by this payment.

        Args:
            currency: When set, compare amounts in this foreign currency
                      instead of company currency.
        """
        payment_amount = self._get_payment_amount(payment_line, current_move)
        if currency:
            current_invoice_amount = abs(
                sum(
                    current_move.line_ids.filtered(
                        lambda l: (
                            l.account_id.account_type
                            in ("asset_receivable", "liability_payable")
                            and not l.reconciled
                        )
                    ).mapped("amount_residual_currency")
                )
            )
        else:
            current_invoice_amount = abs(current_move.amount_residual)

        remaining = payment_amount - current_invoice_amount

        if remaining <= 0:
            return self.env["account.move"]

        # Find other unpaid invoices for same partner
        invoice_domain = [
            ("id", "!=", current_move.id),
            ("state", "=", "posted"),
            ("move_type", "=", current_move.move_type),
            ("payment_state", "in", ("not_paid", "partial")),
            ("commercial_partner_id", "=", current_move.commercial_partner_id.id),
            ("date", ">=", RECONCILE_FROM_DATE),
        ]
        if currency:
            invoice_domain.append(("currency_id", "=", currency.id))

        other_invoices = self.env["account.move"].search(
            invoice_domain, order="invoice_date asc"
        )

        # Select invoices that fit within remaining payment amount
        selected = self.env["account.move"]
        for inv in other_invoices:
            if currency:
                # Use pay term lines' residual_currency for accuracy
                inv_pay_lines = inv.line_ids.filtered(
                    lambda l: (
                        l.account_id.account_type
                        in ("asset_receivable", "liability_payable")
                        and not l.reconciled
                    )
                )
                inv_amount = abs(sum(inv_pay_lines.mapped("amount_residual_currency")))
            else:
                inv_amount = abs(inv.amount_residual_signed)
            if inv_amount <= remaining:
                selected |= inv
                remaining -= inv_amount
                if remaining <= 0:
                    break

        return selected

    # ==========================================
    # ADVR CREATION
    # ==========================================

    def _create_advr_for_residual_invoice_lines(self, pay_term_lines):
        """Carry a customer's remaining instalments in one entry and its reversal."""
        pay_term_lines.invalidate_recordset(
            ["amount_residual", "amount_residual_currency", "reconciled"]
        )
        remaining = pay_term_lines.filtered(
            lambda l: (
                not l.reconciled
                and abs(l.amount_residual) > 0.01
                and l.journal_id.code not in ("ADVR",) + CURRENCY_DIFF_JOURNALS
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

        customer_lines = remaining.filtered(
            lambda l: l.account_type == "asset_receivable"
        )
        for partner in customer_lines.partner_id:
            self._create_advr_for_lines(
                customer_lines.filtered(lambda l: l.partner_id == partner),
                journal,
                devir_account,
            )
        # Supplier reconciliation keeps its individual entries.
        for line in remaining - customer_lines:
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

    # ==========================================
    # SCENARIO 1: EXACT MATCH (1:1)
    # ==========================================

    def _try_exact_match_reconcile(self, move, pay_term_lines):
        """Find payment with exact or near-exact matching amount.

        Supports cross-currency matching (e.g., USD invoice paid with TRY):
        both amounts are compared in the invoice currency.
        If difference is under RESIDUAL_TOLERANCE (1 unit), reconcile and create
        ADVR for the residual to achieve full reconciliation.

        Returns True if reconciliation successful.
        """
        domain = self._get_payment_lines_domain(move, pay_term_lines.account_id.ids)
        payment_lines = self.env["account.move.line"].search(domain)

        for payment_line in payment_lines:
            payment_amount = self._get_payment_amount(payment_line, move)
            invoice_amount = abs(sum(pay_term_lines.mapped("amount_residual_currency")))

            diff = abs(payment_amount - invoice_amount)

            if diff <= RESIDUAL_TOLERANCE:
                try:
                    with self.env.cr.savepoint():
                        lines_to_reconcile = payment_line + pay_term_lines
                        lines_to_reconcile.reconcile()

                        _logger.info(
                            "Exact match: Invoice %s with payment %s (diff: %.2f)",
                            move.name,
                            payment_line.move_id.name,
                            diff,
                        )

                        # Create ADVR for invoice residual if not fully matched
                        if diff > 0.01:
                            self._create_advr_for_residual_invoice_lines(pay_term_lines)

                        return True
                except Exception as e:
                    _logger.error("Exact match failed for %s: %s", move.name, e)
                    continue

        return False

    # ==========================================
    # SCENARIO 2: MANY PAYMENTS TO ONE INVOICE (N:1)
    # ==========================================

    def _try_many_payments_to_one_invoice(self, move, pay_term_lines):
        """Reconcile multiple payments against single invoice.

        Use case: Customer pays invoice in installments.
        Selects payments up to invoice amount, creates ADVR for any shortfall.
        """
        domain = self._get_payment_lines_domain(move, pay_term_lines.account_id.ids)
        all_payment_lines = self.env["account.move.line"].search(
            domain, order="date asc, id asc"
        )

        if not all_payment_lines:
            return False

        # Use foreign currency when invoice is in foreign currency
        use_foreign = move.currency_id and move.currency_id != move.company_currency_id

        if use_foreign:
            invoice_amount = abs(sum(pay_term_lines.mapped("amount_residual_currency")))
        else:
            invoice_amount = abs(move.amount_residual)

        if invoice_amount == 0:
            return False

        # Select payments up to invoice amount (don't grab excess payments)
        selected_payments = self.env["account.move.line"]
        running_total = 0.0

        for payment_line in all_payment_lines:
            payment_amount = self._get_payment_amount(payment_line, move)
            selected_payments |= payment_line
            running_total += payment_amount

            # Stop once we've reached or exceeded invoice amount
            if running_total >= invoice_amount:
                break

        if not selected_payments:
            return False

        try:
            with self.env.cr.savepoint():
                lines_to_reconcile = pay_term_lines + selected_payments
                lines_to_reconcile.reconcile()

                match_percentage = min(running_total, invoice_amount) / invoice_amount
                _logger.info(
                    "N:1 reconcile: Invoice %s with %d payments (%.1f%% match)",
                    move.name,
                    len(selected_payments),
                    match_percentage * 100,
                )

                # ADVR only for near-matches (>=90%), skip for large gaps
                if match_percentage >= MATCH_THRESHOLD:
                    self._create_advr_for_residual_invoice_lines(pay_term_lines)

                return True
        except Exception as e:
            _logger.error("N:1 reconciliation failed for %s: %s", move.name, e)
            return False

    # ==========================================
    # SCENARIO 3: ONE PAYMENT TO MANY INVOICES (1:N)
    # ==========================================

    def _try_one_payment_to_many_invoices(self, move, pay_term_lines):
        """Check if a larger payment can cover this invoice plus others.

        Supports cross-currency matching (e.g., TRY payment for USD invoices).
        Use case: Customer sends bulk payment covering multiple invoices.
        Requires 90% match threshold, creates ADVR for residual.
        """
        domain = self._get_payment_lines_domain(move, pay_term_lines.account_id.ids)
        payment_lines = self.env["account.move.line"].search(domain)

        # Use foreign currency when invoice is in foreign currency
        use_foreign = move.currency_id and move.currency_id != move.company_currency_id

        if use_foreign:
            invoice_amount = abs(sum(pay_term_lines.mapped("amount_residual_currency")))
        else:
            invoice_amount = abs(move.amount_residual)

        for payment_line in payment_lines:
            payment_amount = self._get_payment_amount(payment_line, move)

            # Payment must be larger than invoice
            if payment_amount <= invoice_amount:
                continue

            # Find other invoices this payment could cover
            foreign_currency = move.currency_id if use_foreign else None
            other_invoices = self._find_invoices_for_payment(
                payment_line, move, pay_term_lines.account_id, foreign_currency
            )

            # Calculate total invoice amount (current + others)
            total_invoice_amount = invoice_amount
            all_invoice_lines = pay_term_lines

            for other_move in other_invoices:
                other_lines = other_move.line_ids.filtered(
                    lambda line: (
                        line.account_id.account_type
                        in ("asset_receivable", "liability_payable")
                        and not line.reconciled
                    )
                )
                all_invoice_lines |= other_lines
                if use_foreign:
                    total_invoice_amount += abs(
                        sum(other_lines.mapped("amount_residual_currency"))
                    )
                else:
                    total_invoice_amount += abs(other_move.amount_residual_signed)

            # Calculate match percentage
            potential_match = min(payment_amount, total_invoice_amount)
            max_amount = max(payment_amount, total_invoice_amount)
            if max_amount == 0:
                continue
            match_percentage = potential_match / max_amount

            # Skip if below 90% threshold
            if match_percentage < MATCH_THRESHOLD:
                _logger.debug(
                    "1:N skip: Payment %s match %.1f%% < %.0f%%",
                    payment_line.move_id.name,
                    match_percentage * 100,
                    MATCH_THRESHOLD * 100,
                )
                continue

            try:
                with self.env.cr.savepoint():
                    lines_to_reconcile = payment_line + all_invoice_lines
                    lines_to_reconcile.reconcile()

                    _logger.info(
                        "1:N reconcile: Payment %s with %d invoices (%.1f%% match)",
                        payment_line.move_id.name,
                        len(other_invoices) + 1,
                        match_percentage * 100,
                    )

                    # ADVR for shortfall when payment doesn't fully cover invoices
                    if payment_amount < total_invoice_amount:
                        self._create_advr_for_residual_invoice_lines(all_invoice_lines)

                    return True
            except Exception as e:
                _logger.error("1:N reconciliation failed: %s", e)
                continue

        return False

    # ==========================================
    # OPEN CARRY-FORWARDS
    # ==========================================

    def _get_open_advr_lines(self, partner):
        """Select previous reversals by line partner, also for manual entries."""
        domain = [
            ("journal_id.code", "=", "ADVR"),
            ("move_id.reversed_entry_id", "!=", False),
            ("account_type", "in", ("asset_receivable", "liability_payable")),
            ("parent_state", "=", "posted"),
            ("reconciled", "=", False),
            ("date", ">=", RECONCILE_FROM_DATE),
            ("partner_id", "=", partner.id) if partner else ("partner_id", "!=", False),
        ]
        return self.env["account.move.line"].search(domain, order="date, id")

    def _reconcile_advr_payments(self, carried):
        """Apply leftover payments without creating another carry-forward."""
        carried = carried.filtered(lambda line: not line.reconciled)
        if not carried:
            return False

        # Use the same payment exclusions as invoices, including marketplace fees.
        domain = self._get_payment_lines_domain(False, carried.account_id.ids)
        payments = self.env["account.move.line"].search(
            domain + [("partner_id", "in", carried.partner_id.ids)],
            order="date, id",
        )
        payment_groups = defaultdict(list)
        for line in payments:
            key = (line.partner_id, line.account_id, line.balance < 0)
            payment_groups[key].append(line.id)
        carry_groups = defaultdict(list)
        for line in carried:
            key = (line.partner_id, line.account_id, line.balance > 0)
            if key in payment_groups:
                carry_groups[key].append(line.id)

        reconciled = False
        for key, ids in carry_groups.items():
            try:
                with self.env.cr.savepoint():
                    self._match_advr_payments(
                        carried.browse(ids), payments.browse(payment_groups[key])
                    )
                reconciled = True
            except Exception:
                _logger.exception("Could not reconcile ADVR lines %s", ids)
        return reconciled

    def _match_advr_payments(self, carried, payments):
        """Prefer exact amounts, then let Odoo allocate the rest by maturity."""
        for line in carried:
            for payment in payments:
                if payment.reconciled:
                    continue
                amount = self._get_payment_amount(payment, line)
                if line.currency_id.is_zero(
                    abs(line.amount_residual_currency) - amount
                ):
                    (line + payment).reconcile()
                    break

        carried = carried.filtered(lambda line: not line.reconciled)
        payments = payments.filtered(lambda line: not line.reconciled)
        if carried and payments:
            (carried + payments).reconcile()

    # ==========================================
    # WIZARD AND CRON
    # ==========================================

    def reconcile_partner(self, partner):
        """Reconcile open invoices and carry-forwards for one commercial partner."""
        partner.ensure_one()
        return self._reconcile_open_items(partner)

    def _cron_try_auto_reconcile_move_lines(self):
        """Run the same reconciliation for all partners."""
        self._reconcile_open_items()

    def _reconcile_open_items(self, partner=None):
        """Process invoices first, then apply remaining payments to prior ADVRs."""
        carried = self._get_open_advr_lines(partner)
        domain = [
            ("state", "=", "posted"),
            (
                "move_type",
                "in",
                ("out_invoice", "out_refund", "in_invoice", "in_refund"),
            ),
            ("payment_state", "in", ("not_paid", "partial")),
            ("journal_id.code", "not in", CURRENCY_DIFF_JOURNALS),
            ("date", ">=", RECONCILE_FROM_DATE),
        ]
        if partner:
            domain.append(("commercial_partner_id", "=", partner.id))
        invoices = self.env["account.move"].search(domain, order="invoice_date asc")
        _logger.info("Auto-reconcile: Processing %d invoices", len(invoices))

        reconciled_any = False
        for move in invoices:
            pay_term_lines = move.line_ids.filtered(
                lambda line: (
                    line.account_id.account_type
                    in ("asset_receivable", "liability_payable")
                    and not line.reconciled
                )
            )
            if not pay_term_lines:
                continue

            if (
                self._try_exact_match_reconcile(move, pay_term_lines)
                or self._try_many_payments_to_one_invoice(move, pay_term_lines)
                or self._try_one_payment_to_many_invoices(move, pay_term_lines)
            ):
                reconciled_any = True

        return self._reconcile_advr_payments(carried) or reconciled_any

# Copyright (C) 2025 Ahmet Yiğit Budak (https://github.com/yibudak)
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
from collections import defaultdict

from odoo import Command, api, fields, models
from odoo.tools import float_is_zero


class AccountAccountReconcile(models.Model):
    _inherit = "account.account.reconcile"

    manual_model_id = fields.Many2one(
        "account.reconcile.model",
        check_company=True,
        store=False,
        default=False,
        prefetch=False,
        domain="[('rule_type', '=', 'writeoff_button')]",
    )

    # date = fields.Date(
    #     string="Date",
    #     default=fields.Date.context_today,
    #     required=True,
    #     states={"draft": [("readonly", False)]},
    # )

    can_reconcile = fields.Boolean(sparse="reconcile_data_info")

    def _recompute_data(self, data):
        """
        Prevent onchange error on manual models' lines.
        """
        data["counterparts"] = list(filter(None, data["counterparts"]))
        return super()._recompute_data(data)

    @api.onchange("manual_model_id")
    def _onchange_manual_model_id(self):
        if self.manual_model_id:
            reconciliation_data_copy = self.reconcile_data_info.copy()
            data = reconciliation_data_copy.get("data", [])
            # balance = 0.0
            amount_currency = 0.0
            account_currency = (
                self.account_id.currency_id or self.company_id.currency_id
            )
            company_currency = self.company_id.currency_id

            # 1. Remove current writeoff lines
            for idx, line in enumerate(data):
                if "reconcile_auxiliary" in line.get("reference", ""):
                    reconciliation_data_copy["data"].pop(idx)

            # 2. Compute amount for writeoff lines
            for datum in data:
                # balance += datum["debit"] - datum["credit"]
                amount_currency += datum.get("currency_amount", 0.0)

            if len(data) > 0:
                # 3. Create new writeoff lines
                manual_model_lines = self.manual_model_id.line_ids
                for man_line in manual_model_lines:
                    if man_line.amount_type == "percentage" and not float_is_zero(
                        amount_currency,
                        precision_digits=account_currency.decimal_places,
                    ):
                        # amount = man_line.amount * balance / 100
                        amount_currency = man_line.amount * amount_currency / 100

                        if account_currency != company_currency:
                            amount = account_currency._convert(
                                amount_currency,
                                company_currency,
                                self.company_id,
                                fields.Date.today(),
                            )
                        else:
                            amount = amount_currency

                        datum_new = {
                            # Save the model id in the reference field
                            "reference": (
                                f"reconcile_auxiliary;{self.manual_model_id.id}"
                            ),
                            "id": False,
                            "name": self.manual_model_id.name,
                            "account_id": man_line.account_id.name_get()[0],
                            "partner_id": self.partner_id.name_get()[0],
                            "date": fields.Date.to_string(fields.Date.today()),
                            "currency_id": company_currency.id,
                            "line_currency_id": account_currency.id,
                            "debit": amount < 0 and abs(amount) or 0.0,
                            "credit": amount > 0 and abs(amount) or 0.0,
                            "amount": -amount,
                            "currency_amount": -amount_currency,
                            "kind": "other",
                        }
                        data.append(datum_new)

                        # balance -= amount
                        amount_currency -= amount_currency
            reconciliation_data_copy["can_reconcile"] = True
            reconciliation_data_copy["data"] = data
            self.reconcile_data_info = reconciliation_data_copy

        self.can_reconcile = self.reconcile_data_info.get("can_reconcile", False)

    def reconcile(self):
        """
        Inherited to create writeoff lines and their moves.
        """
        reconciliation_data_copy = self.reconcile_data_info.copy()
        data = reconciliation_data_copy.get("data", [])
        source_lines = self.env["account.move.line"].browse(
            list(reconciliation_data_copy["counterparts"])
        )
        closing_lines = self.env["account.move.line"]

        for datum in data:
            if "reconcile_auxiliary" in datum.get("reference", ""):
                model_id = self.env["account.reconcile.model"].browse(
                    int(datum["reference"].split(";")[1])
                )
                writeoff_account = self.env["account.account"].browse(
                    datum["account_id"][0]
                )
                is_devir = writeoff_account.code.startswith("100.D")
                carry_maturities = (
                    is_devir
                    and model_id.journal_id.code == "ADVR"
                    and self.account_id.account_type == "asset_receivable"
                )
                counterpart_account = (
                    self.account_id
                    if carry_maturities
                    else self.partner_id.property_account_receivable_id
                )
                move_lines = []

                # Create writeoff line
                move_lines.append(
                    {
                        "name": datum["name"],
                        "account_id": datum["account_id"][0],
                        "partner_id": datum["partner_id"][0],
                        "date": datum["date"],
                        "currency_id": datum["line_currency_id"],
                        "balance": datum["amount"],
                        "debit": datum["debit"] if datum["debit"] > 0 else 0.0,
                        "credit": datum["credit"] if datum["credit"] > 0 else 0.0,
                        "amount_currency": datum["currency_amount"],
                    }
                )

                # Create counterpart line
                move_lines.append(
                    {
                        "name": datum["name"],
                        "account_id": counterpart_account.id,
                        "partner_id": datum["partner_id"][0],
                        "date": datum["date"],
                        "currency_id": datum["line_currency_id"],
                        "balance": -datum["amount"],
                        "debit": datum["credit"] if datum["credit"] > 0 else 0.0,
                        "credit": datum["debit"] if datum["debit"] > 0 else 0.0,
                        "amount_currency": -datum["currency_amount"],
                    }
                )

                move = self.env["account.move"].create(
                    {
                        "journal_id": model_id.journal_id.id,
                        "move_type": "entry",
                        "date": datum["date"],
                        "ref": datum["name"],
                        "line_ids": [(0, 0, line) for line in move_lines],
                    }
                )
                move.action_post()

                writeoff_line = self.env["account.move.line"].search(
                    [
                        ("move_id", "=", move.id),
                        ("account_id", "=", self.account_id.id),
                    ],
                    limit=1,
                )

                if carry_maturities:
                    closing_lines |= writeoff_line
                elif is_devir:
                    wiz = self.env["account.move.reversal"].create(
                        {
                            "move_ids": [(6, 0, [move.id])],
                            "journal_id": model_id.journal_id.id,
                            "date_mode": "entry",
                        }
                    )
                    wiz.reverse_moves()
                    wiz.new_move_ids.filtered(
                        lambda nm: nm.state == "draft"
                    ).action_post()

                reconciliation_data_copy["counterparts"].append(writeoff_line.id)

        self.reconcile_data_info = reconciliation_data_copy
        result = super().reconcile()
        for line in closing_lines:
            self._reverse_customer_devir(line, source_lines)
        return result

    def _reverse_customer_devir(self, closing_line, source_lines):
        """Reopen the booked receivable using the amounts actually matched by Odoo."""
        move = closing_line.move_id
        commands = [
            Command.create(line.copy_data()[0]) for line in move.line_ids - closing_line
        ]
        for portion in self._devir_maturity_amounts(closing_line, source_lines):
            commands.append(Command.create(closing_line.copy_data(portion)[0]))
        wizard = self.env["account.move.reversal"].new(
            {"journal_id": move.journal_id.id, "date_mode": "entry"}
        )
        defaults = wizard._prepare_default_reversal(move)
        defaults["line_ids"] = commands
        reversal = move._reverse_moves([defaults], cancel=False)
        reversal.action_post()

    def _devir_maturity_amounts(self, line, sources):
        """Split the booked amounts by maturity, preserving rounding."""
        amounts = defaultdict(float)
        total = line.amount_currency or line.balance
        currency = (
            line.currency_id if line.amount_currency else line.company_currency_id
        )
        is_credit = total < 0
        partials = line.matched_debit_ids if is_credit else line.matched_credit_ids
        for partial in partials:
            source = partial.debit_move_id if is_credit else partial.credit_move_id
            if source not in sources or source.partner_id != line.partner_id:
                continue
            amount = partial.amount
            if line.amount_currency:
                amount = (
                    partial.credit_amount_currency
                    if is_credit
                    else partial.debit_amount_currency
                )
            if amount:
                amounts[source.date_maturity or source.date] += (
                    -amount if is_credit else amount
                )

        # Any unallocated amount still belongs to the original entry date.
        remainder = currency.round(total - sum(amounts.values()))
        if remainder or not amounts:
            amounts[line.date] += remainder

        portions = []
        allocated = allocated_balance = 0.0
        for maturity, amount in amounts.items():
            allocated += amount
            # Round cumulative amounts so many small instalments cannot over-allocate.
            balance = (
                line.company_currency_id.round(line.balance * allocated / total)
                if total
                else 0.0
            )
            portions.append(
                {
                    "date_maturity": maturity,
                    "amount_currency": line.currency_id.round(amount)
                    if line.amount_currency
                    else 0.0,
                    "balance": line.company_currency_id.round(
                        balance - allocated_balance
                    ),
                }
            )
            allocated_balance = balance
        return portions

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
from odoo import api, models


class AccountBankStatementLine(models.Model):
    _inherit = "account.bank.statement.line"

    # def _synchronize_from_moves(self, changed_fields):
    #     """
    #     Convert payments amount_currency and currency_id fields related
    #     to the partner currency. This function is the same as the one
    #     in account_payment.
    #     """
    #     res = super()._synchronize_from_moves(changed_fields)
    #     self = self.with_context(skip_account_move_synchronization=True)
    #     for line in self.mapped("line_ids"):
    #         account_currency = line.account_id.currency_id
    #         if account_currency and line.currency_id != account_currency:
    #             line.currency_id = account_currency
    #             line.invalidate_cache(["currency_rate"])  # Recompute currency rate
    #             line.amount_currency = line.currency_id.round(
    #                 line.balance * line.currency_rate
    #             )  # Recompute amount_currency

    #     return res

    @api.onchange("manual_partner_id")
    def _onchange_manual_partner_id(self):
        """
        Automatically set partner's account to manual account field.
        """
        for line in self:
            if line.manual_partner_id:
                line.manual_account_id = (
                    line.manual_partner_id.property_account_receivable_id
                )

    def _get_reconcile_line(self, line, kind, **kwargs):
        """
        Overriden to convert a counterpart with the Currency Rate Field of its
        partner, as the partner's invoices do. `res.currency._convert` reads
        `rate_type` from the context of the currency it is called on, and the
        widget takes currencies from the statement line and from the line.
        """
        partner = line.partner_id or self.partner_id
        if partner.property_rate_field not in (False, "rate"):
            self = self.with_context(rate_type=partner.property_rate_field)
            line = line.with_env(self.env)
        return super()._get_reconcile_line(line, kind, **kwargs)

    def _get_bank_rate(self, currency):
        """The rate the bank line is booked at, when it is in ``currency``.

        The bank gave the foreign amount itself, so the reconcile widget must
        split that amount instead of converting the balance again: a rate that
        arrived after the import, or the partner's Currency Rate Field, would
        settle another foreign amount than the one received.
        """
        liquidity_line = self._seek_for_lines()[0][:1]
        if liquidity_line.currency_id != currency or not liquidity_line.balance:
            return 0.0
        return liquidity_line.amount_currency / liquidity_line.balance

    @api.onchange(
        "manual_account_id",
        "manual_partner_id",
        "manual_name",
        "manual_amount",
        "analytic_distribution",
        "manual_amount_in_currency",
    )
    def _onchange_manual_reconcile_vals(self):
        """
        Overriden to convert a foreign amount typed on the line back with the
        rate of the bank line, as `_get_manual_reconcile_vals` does.
        """
        currency = self.manual_in_currency_id
        if (
            currency
            and currency != self.company_id.currency_id
            and not self.manual_line_id
            and currency.compare_amounts(
                self.manual_amount_in_currency, self.previous_manual_amount_in_currency
            )
        ):
            rate = self._get_bank_rate(currency)
            if rate:
                self.manual_amount = self.company_id.currency_id.round(
                    self.manual_amount_in_currency / rate
                )
                self.previous_manual_amount_in_currency = self.manual_amount_in_currency
        return super()._onchange_manual_reconcile_vals()

    def _get_manual_reconcile_vals(self):
        """
        Overriden to honor the account's own currency on manual/write-off
        reconcile lines. OCA builds the data line in the company currency and
        the move-line `_compute_currency_id` override never runs here (the line
        is created with an explicit currency_id), so we set the line currency
        and amount from the chosen account here. Fires on manual_account_id
        change via OCA's `_onchange_manual_reconcile_vals`, so changing the
        account re-derives the currency too. The amount is converted with the
        rate of the bank line when it is in the account's currency, and with the
        Currency Rate Field of the line's partner otherwise.
        """
        partner = self.manual_partner_id or self.partner_id
        if partner.property_rate_field not in (False, "rate"):
            self = self.with_context(rate_type=partner.property_rate_field)
        vals = super()._get_manual_reconcile_vals()
        account_currency = self.manual_account_id.currency_id
        company_currency = self.company_id.currency_id
        if account_currency and account_currency != company_currency:
            vals["currency_id"] = company_currency.id
            vals["line_currency_id"] = account_currency.id
            rate = self._get_bank_rate(account_currency)
            if rate:
                vals["currency_amount"] = account_currency.round(
                    self.manual_amount * rate
                )
            else:
                vals["currency_amount"] = company_currency._convert(
                    self.manual_amount,
                    account_currency,
                    self.company_id,
                    self.date,
                )
        return vals

    def _reconcile_bank_line_edit(self, data):
        """
        Overriden to fill partner when bank line reconciliation done.
        """
        res = super()._reconcile_bank_line_edit(data)
        partner = self.mapped("line_ids.partner_id")
        if len(partner) == 1:
            self.partner_id = partner
        return res

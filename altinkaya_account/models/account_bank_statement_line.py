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

    def _get_booked_rate(self):
        """
        Company amount of one unit of the bank line's currency, as booked.

        The rates table is not read again: the rate of the day can arrive after
        the bank line, and the amount that the bank reported would change.
        """
        liquidity_lines, _suspense_lines, _other_lines = self._seek_for_lines()
        bank_amount = self.amount_currency or self.amount
        return bank_amount and sum(liquidity_lines.mapped("balance")) / bank_amount

    def _get_manual_rate(self, currency):
        """
        Company amount of one unit of `currency` on the selected line, as booked
        on its journal item or on the bank line. Only another currency takes the
        rates table, with the Currency Rate Field of the line's partner.
        """
        item = self.manual_line_id
        if item.currency_id == currency and item.amount_currency:
            return item.balance / item.amount_currency
        if currency == self._get_reconcile_currency():
            booked_rate = self._get_booked_rate()
            if booked_rate:
                return booked_rate
        partner = self.manual_partner_id or self.partner_id
        if partner.property_rate_field not in (False, "rate"):
            currency = currency.with_context(rate_type=partner.property_rate_field)
        return currency._get_conversion_rate(
            currency, self.company_id.currency_id, self.company_id, self.date
        )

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
        Overriden to convert a typed amount only once. OCA converts a typed
        foreign amount with the rates table and derives it again from the
        result, and it does not touch the foreign amount when the company
        amount is typed.
        """
        currency = self.manual_in_currency_id
        company_currency = self.company_id.currency_id
        line = next(
            (
                line
                for line in self.reconcile_data_info.get("data", [])
                if line["reference"] == self.manual_reference
            ),
            None,
        )
        if line and currency:
            if currency.compare_amounts(
                self.manual_amount_in_currency, self.previous_manual_amount_in_currency
            ):
                self.manual_amount = company_currency.round(
                    self.manual_amount_in_currency * self._get_manual_rate(currency)
                )
            elif company_currency.compare_amounts(self.manual_amount, line["amount"]):
                self.manual_amount_in_currency = currency.round(
                    self.manual_amount / self._get_manual_rate(currency)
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
        account re-derives the currency too.

        The foreign amount of the bank and of a matched journal item is known,
        so it is kept. Only an amount in another currency is converted, when it
        does not have the rate of the line's partner yet.
        """
        vals = super()._get_manual_reconcile_vals()
        if self.manual_line_id:
            vals["currency_amount"] = self.manual_amount_in_currency
            return vals
        company_currency = self.company_id.currency_id
        bank_currency = self._get_reconcile_currency()
        currency = self.manual_account_id.currency_id
        if not currency or currency == company_currency:
            currency = bank_currency
        vals["currency_id"] = company_currency.id
        vals["line_currency_id"] = currency.id
        rate = self._get_manual_rate(currency)
        if currency != self.manual_in_currency_id or (
            currency != bank_currency
            and company_currency.compare_amounts(
                self.manual_amount, self.manual_amount_in_currency * rate
            )
        ):
            vals["currency_amount"] = currency.round(self.manual_amount / rate)
        return vals

    def _reconcile_data_by_model(self, data, reconcile_model, reconcile_auxiliary_id):
        """
        Overriden to give the write-off lines the rate of the bank line.
        """
        new_data, reconcile_auxiliary_id = super()._reconcile_data_by_model(
            data, reconcile_model, reconcile_auxiliary_id
        )
        booked_rate = self._get_booked_rate()
        if booked_rate:
            currency = self._get_reconcile_currency()
            for line in new_data:
                if line not in data:
                    line["currency_amount"] = currency.round(
                        line["amount"] / booked_rate
                    )
        return new_data, reconcile_auxiliary_id

    def _reconcile_bank_line_edit(self, data):
        """
        Overriden to fill partner when bank line reconciliation done.
        """
        res = super()._reconcile_bank_line_edit(data)
        partner = self.mapped("line_ids.partner_id")
        if len(partner) == 1:
            self.partner_id = partner
        return res

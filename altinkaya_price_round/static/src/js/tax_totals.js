/** @odoo-module **/

import {TaxTotalsComponent} from "@account/components/tax_totals/tax_totals";
import {formatMonetary} from "@web/views/fields/formatters";
import {patch} from "@web/core/utils/patch";

patch(TaxTotalsComponent.prototype, "altinkaya_price_round.TaxTotalsComponent", {
    /**
     * The widget adds up the total itself. Round it to 2 decimals like the server does.
     *
     * @override
     */
    formatData(props) {
        this._super(...arguments);
        const currency = props.record.data.currency_id;
        this.totals.amount_total = Number(this.totals.amount_total.toFixed(2));
        this.totals.formatted_amount_total = formatMonetary(this.totals.amount_total, {
            currencyId: currency && currency[0],
        });
    },
});

/** @odoo-module **/

import {Component, useState} from "@odoo/owl";
import {registry} from "@web/core/registry";

class ExpectedConsumptionButton extends Component {
    setup() {
        this.state = useState({applying: false});
    }

    /** Fill the current form draft through its normal onchange. */
    async applyQuantity() {
        this.state.applying = true;
        try {
            await this.props.record.update({apply_expected_consumption: true});
        } finally {
            this.state.applying = false;
        }
    }
}

ExpectedConsumptionButton.template = "altinkaya_mrp.ExpectedConsumptionButton";
registry.category("view_widgets").add(
    "altinkaya_expected_consumption",
    ExpectedConsumptionButton
);

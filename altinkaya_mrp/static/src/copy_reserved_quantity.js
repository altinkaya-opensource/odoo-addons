/** @odoo-module **/

import {registry} from "@web/core/registry";
import {UomWidgetOwl} from "@web_widget_uom_view_precision/js/uom_widget";

class CopyReservedQuantity extends UomWidgetOwl {
    get canCopy() {
        const {record, name} = this.props;
        return (
            !record.isVirtual &&
            !record.isReadonly(name) &&
            !["done", "cancel"].includes(record.data.state)
        );
    }

    /** Copy the reserved quantity into the editable row draft. */
    copy() {
        const {record, name} = this.props;
        return record.update({[name]: record.data.reserved_uom_qty});
    }
}

CopyReservedQuantity.template = "altinkaya_mrp.CopyReservedQuantity";
registry.category("fields").add("copy_reserved_quantity", CopyReservedQuantity);

# Copyright 2026 Yiğit Budak (https://github.com/yibudak)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from odoo import _, fields, models
from odoo.exceptions import UserError


class MailTemplate(models.Model):
    _inherit = "mail.template"

    attach_approved_quote = fields.Boolean(
        string="Attach approved quotation",
        help="Send the approved quotation / PI of the purchase order with the "
        "template's files. An order without one is not sent.",
    )

    def generate_email(self, res_ids, field_names):
        """Add the approved quotation of each order to the e-mail, when the
        template asks for it; an order without one raises instead."""
        results = super().generate_email(res_ids, field_names)
        if not self.attach_approved_quote or self.model != "purchase.order":
            return results
        multi_mode = not isinstance(res_ids, int)
        generated = results if multi_mode else {res_ids: results}
        for res_id, values in generated.items():
            values["attachment_ids"] = [
                *values.get("attachment_ids", []),
                *self._approved_quote_ids(res_id),
            ]
        return results

    def _approved_quote_ids(self, res_id):
        """The approved quotation of an order, as a list of one attachment id."""
        order = self.env["purchase.order"].browse(res_id)
        if not order.approved_quote_attachment_id:
            raise UserError(
                _(
                    "%s has no approved quotation: attach it to the order first.",
                    order.name,
                )
            )
        return [order.approved_quote_attachment_id.id]

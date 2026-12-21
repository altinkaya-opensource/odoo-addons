from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    approved_quote_attachment_id = fields.Many2one(
        "ir.attachment",
        string="Approved Quotation / PI",
        domain="[('res_model', '=', 'purchase.order'), ('res_id', '=', id)]",
        copy=False,
        index=True,
        tracking=True,
        ondelete="set null",
    )

    @api.constrains("approved_quote_attachment_id")
    def _check_approved_quote_attachment_id(self):
        """The approved quotation is a file of this order, whatever wrote it."""
        for order in self:
            attachment = order.approved_quote_attachment_id
            if attachment and (attachment.res_model, attachment.res_id) != (
                "purchase.order",
                order.id,
            ):
                raise ValidationError(
                    _("The approved quotation must be a file of %s.", order.name)
                )

    def action_rfq_send(self):
        """
        Override the action_rfq_send method to set the
        email template based on the state of the purchase order.
        """
        res = super().action_rfq_send()
        try:
            rfq_template_id = self.env.ref("purchase.email_template_edi_purchase").id
            po_template_id = self.env.ref(
                "purchase.email_template_edi_purchase_done"
            ).id
        except ValueError:
            return res

        template_id = (
            po_template_id if self.state in ["purchase", "done"] else rfq_template_id
        )

        context = res.get("context", {})
        context["default_template_id"] = template_id
        res["context"] = context

        return res

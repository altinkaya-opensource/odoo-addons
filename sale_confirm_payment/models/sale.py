# Copyright 2025 Ismail Cagan Yilmaz (https://github.com/milleniumkid)
# License LGPL-3.0 or later (http://www.gnu.org/licenses/lgpl).

from lxml import etree

from odoo import api, fields, models
from odoo.tools import float_compare


class SaleOrder(models.Model):
    _inherit = "sale.order"

    provider_id = fields.Many2one(
        "payment.provider",
        related="transaction_ids.provider_id",
        store=True,
    )
    payment_currency_id = fields.Many2one(
        "res.currency",
        string="Payment Currency",
        related="payment_ids.currency_id",
        store=True,
    )
    payment_amount = fields.Monetary(
        string="Amount Payment",
        readonly=True,
        store=True,
        currency_field="payment_currency_id",
        compute="_compute_payment_state",
    )
    payment_ids = fields.Many2many(
        "account.payment",
        string="Payments",
        readonly=True,
    )
    payment_status = fields.Selection(
        [
            ("without", "Without"),
            ("initiated", "Initiated"),
            ("authorized", "Authorized"),
            ("partial", "Partial"),
            ("done", "Done"),
        ],
        default="without",
        compute="_compute_payment_state",
        readonly=True,
        store=True,
    )

    @api.model
    def get_view(self, view_id=None, view_type="form", **options):
        """Omit payment tags when the user cannot read their display names."""
        view = super().get_view(view_id, view_type, **options)
        if view_type == "form" and not self.env["account.payment"].check_access_rights(
            "read", raise_exception=False
        ):
            arch = etree.fromstring(view["arch"])
            for field in arch.xpath(
                "//field[@name='payment_ids' and not(ancestor::field)]"
            ):
                field.getparent().remove(field)
            view["arch"] = etree.tostring(arch, encoding="unicode")
        return view

    def action_confirm_payment(self):
        aw_obj = self.env["ir.actions.act_window"]
        action = aw_obj._for_xml_id("sale_confirm_payment.action_confirm_payment_sale")
        return action

    def _compute_payment_ids(self):
        for order in self:
            order.payment_ids = order.mapped("order_line.invoice_lines.payment_id")

    @api.depends("payment_ids")
    def _compute_payment_state(self):
        for order in self:
            payment_amount = sum(
                order.payment_ids.filtered(lambda p: p.state == "posted").mapped(
                    "amount"
                )
            )
            order.payment_amount = payment_amount
            if payment_amount:
                if float_compare(
                    payment_amount, order.amount_total, precision_digits=0
                ):
                    order.payment_status = "partial"
                else:
                    order.payment_status = "done"

            if not payment_amount:
                order.payment_status = "without"
                if order.transaction_ids:
                    order.payment_status = "initiated"
                    authorized_transaction_ids = order.transaction_ids.filtered(
                        lambda t: t.state == "authorized"
                    )
                    if authorized_transaction_ids:
                        order.payment_status = "authorized"
            return True

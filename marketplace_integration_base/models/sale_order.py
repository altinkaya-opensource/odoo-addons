# Copyright 2026 Ahmet Yigit Budak (https://github.com/yibudak)
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).

from odoo import fields, models

from odoo.addons.queue_job.job import identity_exact

from .marketplace_order import INDIVIDUAL_VAT


class SaleOrder(models.Model):
    _inherit = "sale.order"

    def _marketplace_tracking_bindings(self):
        return []

    def _marketplace_tracking_binding(self):
        # sudo: every salesperson reaches this on confirm and line recompute,
        # without access to the marketplace order models.
        for bindings in self.sudo()._marketplace_tracking_bindings():
            binding = fields.first(bindings)
            if binding:
                return binding
        return False

    def _is_marketplace_order(self):
        return bool(self._marketplace_tracking_binding())

    def _queue_einvoice_registration_check(self):
        """Look up whether the customer is an e-invoice taxpayer.

        Marketplace imports confirm with ``ignore_exception``, which skips the
        exception rule that queues this check for every other order. Without it
        a registered customer gets an e-archive invoice that GIB rejects.
        """
        self.ensure_one()
        partner = self.partner_id.commercial_partner_id
        if partner.sanitized_identifier in (False, INDIVIDUAL_VAT):
            return
        partner.with_delay(identity_key=identity_exact).check_einvoice_registered_user()

    def action_confirm(self):
        """Check the customer's e-invoice status and set tracking numbers."""
        res = super().action_confirm()
        for order in self:
            binding = order._marketplace_tracking_binding()
            if not binding:
                continue
            order._queue_einvoice_registration_check()
            if not binding.cargo_tracking_number:
                continue
            pickings = order.picking_ids.filtered(lambda p: not p.carrier_tracking_ref)
            pickings.carrier_tracking_ref = binding.cargo_tracking_number
        return res

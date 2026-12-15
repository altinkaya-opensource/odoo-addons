# Copyright (C) 2026 Altinkaya Enclosures
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from odoo import _, models

CUPS_STOPPED = 5


class PrintingPrinter(models.Model):
    _inherit = "printing.printer"

    def _not_ready_reason(self):
        """Ask CUPS whether this printer would take a job now.

        Return why not, or False. CUPS cannot tell whether paper comes out:
        a printer that is out of paper or jammed still accepts jobs.
        """
        self.ensure_one()
        connection = self.server_id._open_connection()
        try:
            attributes = connection.getPrinterAttributes(
                self.system_name,
                requested_attributes=["printer-state", "printer-is-accepting-jobs"],
            )
        except Exception:  # no connection, no such queue on the server
            return _("Printer %(printer)s cannot be reached.", printer=self.name)
        if attributes.get("printer-state") == CUPS_STOPPED or not attributes.get(
            "printer-is-accepting-jobs"
        ):
            return _(
                "Printer %(printer)s is paused or not accepting jobs.",
                printer=self.name,
            )
        return False

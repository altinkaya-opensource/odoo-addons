# Copyright (C) 2026 Altinkaya Enclosures
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
import logging

from odoo import models

_logger = logging.getLogger(__name__)


class PrintingPrinter(models.Model):
    _inherit = "printing.printer"

    def print_document(self, report, content, **print_opts):
        """Report a Güncelle print as not sent when its CUPS server is down."""
        if (
            self.env.context.get("package_and_invoice_print")
            and not self.server_id._open_connection()
        ):
            return False
        return super().print_document(report, content, **print_opts)

    def print_file_and_clean(self, file_name, report=None, **print_opts):
        """Log a Güncelle print that fails instead of raising.

        base_report_to_printer sends the job after the transaction commits, out
        of reach of the caller's savepoint. Raising there would answer the RPC
        with an error although the packaging and the invoice are saved.
        """
        try:
            return super().print_file_and_clean(file_name, report=report, **print_opts)
        except Exception:
            if not self.env.context.get("package_and_invoice_print"):
                raise
            _logger.exception("Failed to send a print job to printer %s.", self.name)
            return False

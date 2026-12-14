# Copyright (C) 2026 Altinkaya Enclosures
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from unittest.mock import Mock

from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase

LOGGER = "odoo.addons.delivery_package_barcode.models.printing_printer"


@tagged("post_install", "-at_install")
class TestPackageAndInvoicePrinting(TransactionCase):
    """Güncelle prints after it has saved the packaging and the invoice.

    The test runner prints synchronously, which runs the same
    print_file_and_clean that base_report_to_printer calls after commit.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        server = cls.env["printing.server"].create({"address": "cups.invalid"})
        cls.printer = cls.env["printing.printer"].create(
            {"name": "Depot", "system_name": "depot", "server_id": server.id}
        )

    def _connect(self, **mock):
        self.patch(type(self.env["printing.server"]), "_open_connection", Mock(**mock))

    def _print(self, **context):
        return self.printer.with_context(**context).print_document(None, b"%PDF")

    def test_a_down_server_reports_the_job_as_not_sent(self):
        self._connect(return_value=False)
        self.assertFalse(self._print(package_and_invoice_print=True))

    def test_a_failed_send_is_logged_instead_of_raised(self):
        connection = Mock()
        connection.printFile.side_effect = RuntimeError("printer gone")
        self._connect(return_value=connection)
        with self.assertLogs(LOGGER, "ERROR"):
            self.assertFalse(self._print(package_and_invoice_print=True))
        connection.printFile.assert_called_once()

    def test_other_prints_still_raise(self):
        self._connect(side_effect=UserError("CUPS is down"))
        with self.assertRaises(UserError):
            self._print()

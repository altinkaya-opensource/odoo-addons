# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
import importlib.util
from pathlib import Path

from odoo.tests.common import TransactionCase

MIGRATION = (
    Path(__file__).resolve().parents[1]
    / "migrations"
    / "16.0.1.3.6"
    / "post-migration.py"
)
ACCOUNTING_INBOX = "muhasebe@altinkaya.com"


class TestStatementRecipients(TransactionCase):
    def _statement_templates(self):
        return [
            self.env.ref(f"altinkaya_reports.email_template_edi_send_statement{suffix}")
            for suffix in ("", "_en")
        ]

    def test_statement_replies_go_to_accounting(self):
        """Both statement templates answer to the accounting inbox."""
        partner = self.env["res.partner"].create(
            {"name": "Statement supplier", "email": "supplier@example.com"}
        )
        for template in self._statement_templates():
            values = template.generate_email(partner.id, ["reply_to"])
            self.assertEqual(values["reply_to"], ACCOUNTING_INBOX, template.name)

    def test_migration_restores_reply_address_on_protected_template(self):
        """The post-migration fixes a template whose XML upgrade was skipped."""
        spec = importlib.util.spec_from_file_location("statement_post", MIGRATION)
        migration = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(migration)
        template = self._statement_templates()[0]
        template.reply_to = False
        migration.migrate(self.env.cr, "16.0.1.3.5")
        self.assertEqual(template.reply_to, ACCOUNTING_INBOX)

# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """Set the statement mail reply address on the protected template.

    Template 79 (email_template_edi_send_statement) is noupdate in installed
    databases, so Odoo skips its XML on upgrade (odoo/models.py, _load_records).
    """
    env = api.Environment(cr, SUPERUSER_ID, {})
    for suffix in ("", "_en"):
        template = env.ref(
            f"altinkaya_reports.email_template_edi_send_statement{suffix}",
            raise_if_not_found=False,
        )
        if template:
            template.write({"reply_to": "muhasebe@altinkaya.com"})

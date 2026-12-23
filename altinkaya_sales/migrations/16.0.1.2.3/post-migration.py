# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
import re

from psycopg2.extras import Json

CURRENCY = r'<t t-out="(object(?:\.pricelist_id)?\.currency_id)\.(?:symbol|name)"></t>'
TOTAL = r'<t t-out="[^"]*object\.amount_total[^"]*"></t>'
# The total is printed next to the symbol or the name of its currency.
TOTAL_WITH_CURRENCY = re.compile(rf"{CURRENCY}\s*{TOTAL}|{TOTAL}\s*{CURRENCY}")


def _format_total(match):
    currency = match[1] or match[2]
    return f'<t t-out="format_amount(object.amount_total, {currency})"></t>'


def migrate(cr, version):
    """Print the total of the order e-mails with format_amount.

    An upgrade does not rewrite these templates: they are noupdate, or were
    created in the database.
    """
    cr.execute(
        """
        SELECT id, body_html
          FROM mail_template
         WHERE model = 'sale.order'
           AND body_html::text LIKE '%object.amount_total%'
        """
    )
    for template_id, bodies in cr.fetchall():
        bodies = {
            lang: TOTAL_WITH_CURRENCY.sub(_format_total, body)
            for lang, body in bodies.items()
        }
        cr.execute(
            "UPDATE mail_template SET body_html = %s WHERE id = %s",
            [Json(bodies), template_id],
        )

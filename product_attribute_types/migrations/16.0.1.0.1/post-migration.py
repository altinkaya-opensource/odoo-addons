from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """Fill the numbers that "Create and Edit" left empty."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    env["product.attribute.value"].with_context(active_test=False).search(
        [
            ("attribute_id.attr_type", "=", "numeric"),
            ("numeric_value", "in", [False, 0]),
        ]
    )._fill_numeric_value()

from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """Refresh the variants whose stored routes differ from their source routes.

    New dependencies do not recompute existing records. This runs once every
    module is loaded, so what depends on the routes sees the full code.
    """
    env = api.Environment(cr, SUPERUSER_ID, {})
    products = env["product.product"].with_context(active_test=False).search([])
    stale = products.filtered(
        lambda product: (
            product.route_ids
            != (product.variant_route_ids or product.product_tmpl_id.route_ids)
        )
    )
    env.add_to_compute(products._fields["route_ids"], stale)
    env.flush_all()

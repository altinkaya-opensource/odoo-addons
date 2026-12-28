"""Link each machine to its product.

A printed machine QR holds the id of the machine's product, so a scan finds the
machine only through product_id, which nobody had filled in. The two share a
code: product E01 is machine E01-BL200EK.
"""

import logging

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    # Only the Makineler category: service products share codes such as B-05.
    cr.execute(
        """
        UPDATE x_makine machine
           SET product_id = match.product_id
          FROM (
                SELECT product.default_code AS code, MIN(product.id) AS product_id
                  FROM product_product product
                  JOIN product_template template
                    ON template.id = product.product_tmpl_id
                  JOIN product_category category
                    ON category.id = template.categ_id
                 WHERE product.active
                   AND category.name = 'Makineler'
              GROUP BY product.default_code
                HAVING COUNT(*) = 1
               ) match
         WHERE machine.product_id IS NULL
           AND match.code = SPLIT_PART(machine.x_kod, '-', 1)
        """
    )
    _logger.info("Linked %s machines to their products", cr.rowcount)

# Copyright 2014-2016 Mikel Arregui - AvanzOSC
# Copyright 2014-2016 Oihane Crucelaegui - AvanzOSC
# Copyright 2016 Pedro M. Baeza <pedro.baeza@tecnativa.com>
# Copyright 2025 Ümithan Güldemir <guldemirumithan@gmail.com>
# License AGPL-3 - See http://www.gnu.org/licenses/agpl-3.0.html

import logging
import re

from odoo import api, fields, models

_logger = logging.getLogger(__name__)

NUMBER_PATTERN = re.compile(r"\d+(?:[.,]\d+)?")


class ProductAttribute(models.Model):
    _inherit = "product.attribute"

    attr_type = fields.Selection(
        required=True,
        string="Type",
        default="select",
        selection=[("select", "Select"), ("range", "Range"), ("numeric", "Numeric")],
    )


class ProductAttributeLine(models.Model):
    _inherit = "product.template.attribute.line"

    default = fields.Many2one("product.attribute.value")
    attr_type = fields.Selection(
        string="Type", store=False, related="attribute_id.attr_type"
    )


class ProductAttributeValue(models.Model):
    _inherit = "product.attribute.value"

    attr_type = fields.Selection(string="Type", related="attribute_id.attr_type")
    numeric_value = fields.Float(digits=(12, 6))
    min_range = fields.Float("Min", digits=(12, 6))
    max_range = fields.Float("Max", digits=(12, 6))

    @api.onchange("name")
    def onchange_name(self):
        if self.attr_type == "numeric" and self.name:
            try:
                self.numeric_value = float(
                    ("".join([c for c in self.name if c in "1234567890,."])).replace(
                        ",", "."
                    )
                )
            except Exception as exc:
                _logger.error(
                    "Error converting attribute value %s to numeric: %s",
                    self.name,
                    exc,
                )
                pass

    def write(self, vals):
        if vals.get("name", False):
            if vals.get("attr_type") == "numeric" or self.attr_type == "numeric":
                if vals.get("numeric_value", 0.0) == 0.0 or self.numeric_value == 0.00:
                    try:
                        vals["numeric_value"] = float(
                            (
                                "".join(
                                    [
                                        c
                                        for c in vals.get("name", "")
                                        if c in "1234567890,."
                                    ]
                                )
                            ).replace(",", ".")
                        )
                    except Exception as exc:
                        _logger.error(
                            "Error converting attribute value %s to numeric: %s",
                            vals.get("name", ""),
                            exc,
                        )
        return super().write(vals)

    @api.model_create_multi
    def create(self, vals_list):
        values = super().create(vals_list)
        values._fill_numeric_value()
        return values

    def _fill_numeric_value(self):
        """Read the missing number of numeric values from their name.

        The name is read from the record: "Create and Edit" sends it as
        ``default_name`` in the context, not in the values. A name with more
        than one number, such as "6-16 mm", has no single value and is skipped.
        """
        for value in self:
            if value.attr_type != "numeric" or value.numeric_value:
                continue
            numbers = NUMBER_PATTERN.findall(value.name or "")
            if len(numbers) == 1:
                value.numeric_value = float(numbers[0].replace(",", "."))

import re
from textwrap import wrap

from odoo import _, fields, models
from odoo.exceptions import UserError


class PrintingPrinter(models.Model):
    _inherit = "printing.printer"

    type = fields.Char(string="Printer Type", size=64)
    printer_label_two_columns = fields.Boolean(
        string="Two-column printer labels", default=True
    )

    def _check_godex_destination(self):
        if not self or not self.active or self.type not in ("GODEX", "GODEX300"):
            raise UserError(_("Select an active GODEX or GODEX300 label printer."))

    def _printer_label_lines(self):
        """Keep queue names within one column and strip EZPL command markers."""
        self.ensure_one()
        name = re.sub(r"[\x00-\x1f^~]+", " ", self.name)
        return wrap(name, width=22, max_lines=3, placeholder="...")


class ResUsers(models.Model):
    _inherit = "res.users"

    printing_printer_id = fields.Many2one(domain=[("type", "=", False)])
    context_def_label_printer = fields.Many2one(domain=[("type", "!=", False)])


class IrActionsReport(models.Model):
    _inherit = "ir.actions.report"

    def behaviour(self):
        """Printer asset labels always go to the user's label queue."""
        if self.report_name != "product_label_print.report_printer_label":
            return super().behaviour()
        printer = self.env.user.context_def_label_printer
        printer._check_godex_destination()
        return {"action": "server", "printer": printer, "tray": False}

# Copyright 2026 Yiğit Budak, Altinkaya Enclosures
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from odoo import api, fields, models


class StockKardexCall(models.Model):
    """One command sent to a machine. The latest one is its last known state."""

    _name = "stock.kardex.call"
    _description = "Kardex Tray Call"
    _order = "id desc"

    kardex_id = fields.Many2one(
        comodel_name="stock.kardex",
        required=True,
        index=True,
        ondelete="cascade",
    )
    operation = fields.Selection(
        selection=[("bring", "Bring Tray"), ("return", "Send Tray Back")],
        required=True,
    )
    shelf_no = fields.Char()
    tray_id = fields.Many2one(comodel_name="stock.location")
    user_id = fields.Many2one(comodel_name="res.users", string="Called By")
    state = fields.Selection(
        selection=[("running", "Moving"), ("done", "Done"), ("failed", "Failed")],
        default="running",
        required=True,
    )
    date_start = fields.Datetime(string="Called On", default=fields.Datetime.now)
    date_end = fields.Datetime(string="Finished On")
    duration = fields.Integer(
        string="Duration (s)", compute="_compute_duration", store=True
    )
    error = fields.Char()

    @api.depends("date_start", "date_end")
    def _compute_duration(self):
        for call in self:
            call.duration = (
                (call.date_end - call.date_start).total_seconds()
                if call.date_start and call.date_end
                else 0
            )

# Copyright 2026 Yiğit Budak, Altinkaya Enclosures
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
import socket
import uuid
from contextlib import contextmanager
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .jmif_request import JMIF_BLOCKING_TIMEOUT, JmifRequest


class StockKardex(models.Model):
    """A physical Kardex vertical lift, reachable through a JMIF gateway.

    Its ``location_id`` is the root stock.location of the machine; tray and cell
    locations live under it (see stock_location.py).
    """

    _name = "stock.kardex"
    _description = "Kardex Vertical Lift"

    name = fields.Char(required=True)
    active = fields.Boolean(default=True)
    location_id = fields.Many2one(
        comodel_name="stock.location",
        string="Root Location",
        required=True,
        ondelete="restrict",
        help="Top stock location of the machine. Trays and cells hang under it.",
    )
    address = fields.Char(
        required=True,
        help="JMIF machine address, e.g. VLM-1",
    )
    # Location-code inputs (depot-corridor-cabinet-shelf-bin). These three identify
    # the machine; the shelf lives on the tray and the bin on the cell.
    depot_no = fields.Integer(default=2)
    corridor_no = fields.Integer(default=0)
    cabinet_no = fields.Integer(help="This machine's number, used in the cell code.")
    host = fields.Char(required=True, help="JMIF gateway host/IP")
    port = fields.Char(required=True, default="5600")
    jmif_user = fields.Char(groups="stock.group_stock_manager")
    jmif_password = fields.Char(groups="stock.group_stock_manager")
    tray_location_ids = fields.Many2many(
        comodel_name="stock.location",
        compute="_compute_tray_location_ids",
        string="Trays",
    )

    def _compute_tray_location_ids(self):
        for kardex in self:
            kardex.tray_location_ids = self.env["stock.location"].search(
                [
                    ("id", "child_of", kardex.location_id.id),
                    ("tray_type_id", "!=", False),
                ]
            )

    _sql_constraints = [
        (
            "location_id_unique",
            "unique(location_id)",
            "A Kardex is already linked to this location.",
        ),
    ]

    _CODE_FIELDS = ("depot_no", "corridor_no", "cabinet_no")

    def _sync_tray_cell_names(self):
        """Resync the codes of every cell under these machines' trays.

        Uses a flushed direct search (not the cached tray_location_ids compute) so it
        also works when trays already exist when the machine is created/reconfigured.
        """
        self.env.flush_all()
        for kardex in self.filtered("location_id"):
            self.env["stock.location"].search(
                [
                    ("id", "child_of", kardex.location_id.id),
                    ("tray_type_id", "!=", False),
                ]
            )._sync_cell_names()

    @api.model_create_multi
    def create(self, vals_list):
        kardexes = super().create(vals_list)
        kardexes._sync_tray_cell_names()
        return kardexes

    def write(self, vals):
        res = super().write(vals)
        if set(self._CODE_FIELDS) & vals.keys():
            self._sync_tray_cell_names()
        return res

    def _get_connector(self):
        """Build a JMIF connector for this machine.

        The credentials are manager-only fields, so read them with elevation: a
        stock user may trigger a tray move without being able to see the secret.
        """
        self.ensure_one()
        secret = self.sudo()
        return JmifRequest(
            self.host,
            self.port,
            user=secret.jmif_user,
            password=secret.jmif_password,
        )

    def _send(self, task_type, carrier, **kw):
        """Send one operation to the machine and return the connector response.

        JMIF holds the HTTP connection open until the tray physically arrives at (or
        returns from) the opening and sends the final code, so the operator knows the
        tray is ready before scanning.

        Raises a UserError on any hardware/transport failure. On success returns the
        connector dict (``{code, task_id, qty}``).
        """
        self.ensure_one()
        connector = self._get_connector()
        data = {
            "task_type": task_type,
            "task_id": uuid.uuid4().hex,
            "address": self.address,
            "carrier": carrier,
            "pos_x": kw.get("pos_x", "0"),
            "pos_y": kw.get("pos_y", "0"),
            "qty": kw.get("qty", "0"),
            "info1": kw.get("info1", ""),
            "info2": kw.get("info2", ""),
            "info3": kw.get("info3", ""),
        }
        response = connector.request_operation(data)
        # Normalised connector code -> user-facing error. "0" is success.
        errors = {
            "-1": _("The connection to the Kardex was refused."),
            "-2": _(
                "The Kardex response was lost. Did the operation run at the machine? "
                "Check for inconsistencies before retrying."
            ),
            "-3": _(
                "The Kardex didn't confirm the tray in time. The tray may already be "
                "at the opening, waiting for someone at the machine."
            ),
            "-4": _(
                "The Kardex couldn't perform the task. Check the machine for a fault."
            ),
            "-5": _("The Kardex operation was cancelled at the machine."),
            "-6": _(
                "The Kardex stayed busy and didn't take the call. Check whether the "
                "machine is waiting for someone at the opening."
            ),
            "-7": _("The Kardex doesn't know this shelf, or the shelf is in use."),
        }
        code = response.get("code", "")
        if code in errors:
            raise UserError(errors[code])
        return response

    @contextmanager
    def _own_transaction(self):
        """This machine in a transaction that commits at once.

        A command keeps the caller's transaction open until the tray stops. Everyone
        else has to see the move while it runs.
        """
        with self.env.registry.cursor() as cr:
            yield self.with_env(self.env(cr=cr)).sudo()

    @contextmanager
    def _only_command(self):
        """Refuse a second command while this machine moves a tray.

        JMIF would queue it and send the first tray away the moment it arrives, before
        anyone picked from it. The lock belongs to the database connection, so a
        killed worker cannot leave a machine blocked.
        """
        lock = ("stock.kardex", self.id)
        self.env.cr.execute("SELECT pg_try_advisory_lock(hashtext(%s), %s)", lock)
        if not self.env.cr.fetchone()[0]:
            with self._own_transaction() as kardex:
                call = kardex._last_call()
                raise UserError(
                    _(
                        "%(machine)s is moving a tray for %(user)s. "
                        "Try again when it stops.",
                        machine=self.name,
                        user=call.user_id.name or _("another user"),
                    )
                )
        try:
            yield
        finally:
            self.env.cr.execute("SELECT pg_advisory_unlock(hashtext(%s), %s)", lock)

    def _command(self, operation, task_type, carrier, shelf_no):
        """Send a command and record who sent it, when, and how it ended."""
        self.ensure_one()
        user = self.env.user
        with self._only_command():
            with self._own_transaction() as kardex:
                # Nothing else runs now, so an open call belongs to a killed worker.
                last = kardex._last_call()
                if last.state == "running":
                    last.write(
                        {"state": "failed", "error": _("Odoo stopped during the move.")}
                    )
                call_id = last.create(
                    {
                        "kardex_id": kardex.id,
                        "operation": operation,
                        "shelf_no": shelf_no,
                        "tray_id": kardex._find_tray(shelf_no).id,
                        "user_id": user.id,
                    }
                ).id
            result = {"state": "done"}
            try:
                return self._send(task_type, carrier)
            except Exception as error:
                result = {"state": "failed", "error": str(error)}
                raise
            finally:
                with self._own_transaction() as kardex:
                    kardex.env["stock.kardex.call"].browse(call_id).write(
                        {"date_end": fields.Datetime.now(), **result}
                    )

    def _find_tray(self, shelf_no):
        """The tray location with this shelf number, if it is set up in Odoo."""
        trays = self.env["stock.location"]
        if not str(shelf_no).isdigit():
            return trays
        return trays.search(
            [
                ("id", "child_of", self.location_id.id),
                ("tray_type_id", "!=", False),
                ("shelf_no", "=", int(shelf_no)),
            ],
            limit=1,
        )

    def _last_call(self):
        return self.env["stock.kardex.call"].search(
            [("kardex_id", "=", self.id)], limit=1
        )

    def bring_tray(self, carrier):
        """Bring a tray (storage unit ``carrier``) to the opening.

        Blocks until the tray has physically arrived, so the caller knows it is
        ready to scan.
        """
        return self._command("bring", "count", carrier, carrier)

    def return_tray(self, carrier):
        """Send the tray at the opening back to storage.

        JMIF returns a tray with a tray 0 request; code 42 (releaseTray) is C3000-only
        and leaves the tray in the opening. The machine puts away whatever is there,
        so ``carrier`` is neither sent nor recorded. Blocks until the machine confirms
        the tray has been taken back.
        """
        return self._command("return", "release", "0", False)

    @api.model
    def get_tray_status(self):
        """Last known state of every machine, for the mobile app.

        Knows only the commands sent through Odoo: a tray called on the machine's own
        panel does not show here. ``seconds`` is how long the state has lasted, so the
        phone's clock does not matter.
        """
        self.check_access_rights("read")
        now = fields.Datetime.now()
        abandoned = now - timedelta(seconds=JMIF_BLOCKING_TIMEOUT + 60)
        status = []
        for kardex in self.search([], order="name"):
            call = kardex.sudo()._last_call()
            state = {
                ("bring", "running"): "coming",
                ("return", "running"): "going_back",
                ("bring", "done"): "arrived",
                ("return", "done"): "empty",
                ("bring", "failed"): "failed",
                ("return", "failed"): "failed",
            }.get((call.operation, call.state), "unknown")
            if call.state == "running" and call.date_start < abandoned:
                state = "unknown"
            since = call.date_end or call.date_start or now
            status.append(
                {
                    "id": kardex.id,
                    "name": kardex.name,
                    "state": state,
                    "tray_id": call.tray_id.id,
                    "tray": call.tray_id.name or call.shelf_no,
                    "user_id": call.user_id.id,
                    "user": call.user_id.name,
                    "seconds": int((now - since).total_seconds()),
                    "error": call.error,
                }
            )
        return status

    def action_test_connection(self):
        """Open a connection to the gateway and close it again.

        Sends no command. JMIF has no harmless one: a tray 0 request puts away the tray
        at the opening, even while someone picks from it.
        """
        self.ensure_one()
        try:
            socket.create_connection((self.host, int(self.port)), timeout=5).close()
        except OSError as error:
            raise UserError(_("The connection to the Kardex was refused.")) from error
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "type": "success",
                "message": _("Kardex %s answered.") % self.name,
                "sticky": False,
            },
        }

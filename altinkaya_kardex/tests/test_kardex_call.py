# Copyright 2026 Yiğit Budak, Altinkaya Enclosures
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).
from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests.common import TransactionCase, new_test_user

from odoo.addons.altinkaya_kardex.models.jmif_request import JmifRequest


class TestKardexCall(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # The call log commits in its own transaction; keep that inside the test.
        cls.registry.enter_test_mode(cls.cr)
        cls.addClassCleanup(cls.registry.leave_test_mode)
        root = cls.env["stock.location"].create(
            {
                "name": "Kardex T",
                "location_id": cls.env.ref("stock.stock_location_stock").id,
            }
        )
        tray_type = cls.env["stock.location.tray.type"].create(
            {"name": "1x1", "code": "T11", "rows": 1, "cols": 1}
        )
        cls.tray = cls.env["stock.location"].create(
            {
                "name": "T05",
                "location_id": root.id,
                "shelf_no": 5,
                "tray_type_id": tray_type.id,
            }
        )
        cls.kardex = cls.env["stock.kardex"].create(
            {
                "name": "Kardex T",
                "location_id": root.id,
                "address": "KT",
                # Never a real gateway, even if a test forgets to patch it.
                "host": "localhost",
                "port": "1",
            }
        )
        cls.operator = new_test_user(
            cls.env,
            "kardex_operator",
            groups="stock.group_stock_user",
            password="Kardex-Operator-1!",
        )

    def _status(self):
        # The log is written through other cursors; a phone's request starts fresh.
        self.env.invalidate_all()
        return next(
            status
            for status in self.env["stock.kardex"].get_tray_status()
            if status["id"] == self.kardex.id
        )

    def _gateway(self, code="0", seen=None):
        """Answer like the gateway, noting what others see while the tray moves."""

        def request(connector, data):
            if seen is not None:
                seen.append((data["carrier"], self._status()["state"]))
            return {"code": code}

        return patch.object(JmifRequest, "request_operation", request)

    def test_move_is_visible_while_it_runs_and_after(self):
        self.assertEqual(self._status()["state"], "unknown")
        seen = []
        with self._gateway(seen=seen):
            self.tray.with_user(self.operator).action_bring_tray()
        self.assertEqual(seen, [("5", "coming")])
        status = self._status()
        self.assertEqual(status["state"], "arrived")
        self.assertEqual((status["tray"], status["tray_id"]), ("T05", self.tray.id))
        self.assertEqual(status["user_id"], self.operator.id)
        self.assertGreaterEqual(status["seconds"], 0)

        with self._gateway(seen=seen):
            self.tray.with_user(self.operator).action_return_tray()
        # The machine puts away whatever is there: tray 0, no tray claimed.
        self.assertEqual(seen[-1], ("0", "going_back"))
        self.assertEqual(self._status()["state"], "empty")
        self.assertFalse(self._status()["tray"])

    def test_failure_is_recorded_and_raised(self):
        with self._gateway(code="-6"), self.assertRaisesRegex(UserError, "busy"):
            self.kardex.bring_tray("018")
        status = self._status()
        self.assertEqual(status["state"], "failed")
        self.assertIn("busy", status["error"])
        self.assertEqual(status["tray"], "018")
        # The machine is free again afterwards.
        with self._gateway():
            self.kardex.bring_tray("5")
        self.assertEqual(self._status()["state"], "arrived")

    def test_second_command_is_refused_while_a_tray_moves(self):
        calls = self.env["stock.kardex.call"]
        calls.create(
            {
                "kardex_id": self.kardex.id,
                "operation": "bring",
                "user_id": self.operator.id,
            }
        )
        lock = ("stock.kardex", self.kardex.id)
        # A colleague's request holds the machine on another connection.
        other = self.env.registry._db.cursor()
        self.addCleanup(other.close)
        other.execute("SELECT pg_advisory_lock(hashtext(%s), %s)", lock)
        seen = []
        with self._gateway(seen=seen), self.assertRaises(UserError) as refusal:
            self.kardex.bring_tray("5")
        self.assertIn(self.operator.name, str(refusal.exception))
        self.assertFalse(seen)
        other.execute("SELECT pg_advisory_unlock(hashtext(%s), %s)", lock)
        with self._gateway(seen=seen):
            self.kardex.bring_tray("5")
        self.assertEqual(len(seen), 1)

    def test_move_of_a_killed_worker_does_not_stay_open(self):
        call = self.env["stock.kardex.call"].create(
            {"kardex_id": self.kardex.id, "operation": "bring", "shelf_no": "5"}
        )
        self.assertEqual(self._status()["state"], "coming")
        call.date_start = fields.Datetime.now() - timedelta(minutes=10)
        self.assertEqual(self._status()["state"], "unknown")
        with self._gateway():
            self.kardex.return_tray("5")
        call.invalidate_recordset()
        self.assertEqual(call.state, "failed")

    def test_connection_test_sends_no_command(self):
        seen = []
        path = "odoo.addons.altinkaya_kardex.models.stock_kardex.socket"
        with self._gateway(seen=seen), patch(f"{path}.create_connection") as connect:
            self.kardex.action_test_connection()
        connect.assert_called_once_with(("localhost", 1), timeout=5)
        with (
            self._gateway(seen=seen),
            patch(f"{path}.create_connection", side_effect=OSError),
            self.assertRaises(UserError),
        ):
            self.kardex.action_test_connection()
        self.assertFalse(seen)

    def test_operators_read_calls_but_cannot_change_them(self):
        with self._gateway():
            self.kardex.bring_tray("5")
        call = self.env["stock.kardex.call"].search(
            [("kardex_id", "=", self.kardex.id)]
        )
        self.assertEqual(call.with_user(self.operator).shelf_no, "5")
        with self.assertRaises(AccessError):
            call.with_user(self.operator).write({"shelf_no": "6"})

# Copyright 2022 Yiğit Budak (https://github.com/yibudak)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

# Copyright 2024 Ismail Cagan Yilmaz (https://github.com/milleniumkid)
# License LGPL-3.0 or later (http://www.gnu.org/licenses/lgpl).

import logging

import requests

from odoo import _, fields, models
from odoo.exceptions import UserError, ValidationError

_logger = logging.getLogger(__name__)
BULUTSANTRALIM_ENDPOINT = "https://api.bulutsantralim.com"


class BulutsantralimConnector(models.Model):
    """
    Bulutsantralim server object, stores the API key and
    functions to communicate with the server
    """

    _name = "bulutsantralim.connector"
    _description = "Verimor Bulutsantralim Connector"

    name = fields.Char(string="Bulutsantralim Connector Name", required=True)
    active = fields.Boolean(string="Active?", default=True)
    api_key = fields.Char(string="Verimor Bulutsantralim API Key", required=True)
    call_timeout = fields.Integer(
        "Call Timout",
        default=30,
        help="Timeout for call in seconds,"
        " must be between 10 and 60 seconds (default 30)",
    )
    manual_answer = fields.Boolean(
        "Manual Answer?",
        help="If its value is true, it waits for the extension"
        " to pick up the phone (Normally, the extension will"
        " open automatically and the caller will be called).",
        default=False,
    )

    _sql_constraints = [
        (
            "check_call_timeout",
            "CHECK(call_timeout >= 10 AND call_timeout <= 60)",
            "Call timeout must be between 10 and 60.",
        )
    ]

    def _start_call_verimor(self, number, caller):
        payload = {
            "extension": caller,
            "destination": number,
            "manual_answer": self.manual_answer,
            "timeout": self.call_timeout,
        }
        # Verimor reads the key only from the query string, also for POST.
        r = requests.post(
            f"{BULUTSANTRALIM_ENDPOINT}/originate",
            params={"key": self.api_key},
            json=payload,
            timeout=10,
        )
        if r.status_code != 200:
            if r.text == "USER_BUSY":
                raise UserError(_("User is busy."))
            elif r.text == "CALL_REJECTED":
                raise UserError(_("Call rejected."))
            elif r.text == "NO_ANSWER":
                raise UserError(_("No answer."))
            else:
                raise ValidationError(_(f"Bulutsantralim API: {r.text}"))

        return True

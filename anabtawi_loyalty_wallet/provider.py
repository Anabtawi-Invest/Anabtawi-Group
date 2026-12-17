import os
from urllib.parse import quote

import requests
from odoo import _
from odoo.exceptions import UserError


class PassKit:
    def __init__(self, env):
        self.token = os.environ.get("ANABTAWI_PASSKIT_TOKEN")
        self.program = os.environ.get("ANABTAWI_PASSKIT_PROGRAM")
        self.tier = os.environ.get("ANABTAWI_PASSKIT_TIER")
        self.region = os.getenv("ANABTAWI_PASSKIT_REGION", "pub1")
        self.enabled = bool(self.token and self.program and self.tier and
                            self.region in ("pub1", "pub2") and
                            os.getenv("ANABTAWI_PASSKIT_DATABASE") == env.cr.dbname)

    def _request(self, method, path, payload=None, missing_ok=False):
        try:
            response = requests.request(
                method, f"https://api.{self.region}.passkit.io{path}",
                headers={"Authorization": f"Bearer {self.token}"},
                json=payload, timeout=(4, 12), allow_redirects=False,
            )
            if missing_ok and response.status_code == 404:
                return {}
            if not 200 <= response.status_code < 300:
                raise UserError(_("Wallet provider returned HTTP %s.", response.status_code))
            return response.json() if response.content else {}
        except (requests.RequestException, ValueError) as exc:
            raise UserError(_("Wallet provider unavailable. Please retry.")) from exc

    def issue(self, card):
        path = "/members/member/externalId/%s/%s" % (
            quote(self.program, safe=""), quote(card.code, safe=""))
        member = self._request("GET", path, missing_ok=True)
        if not member:
            member = self._request("POST", "/members/member", {
                "programId": self.program, "tierId": self.tier,
                "externalId": card.code, "points": card.points,
                "person": {"displayName": card.partner_id.name},
            })
        if not member.get("id"):
            raise UserError(_("Provider did not return a membership ID."))
        return member["id"]

    def set_points(self, member, points):
        self._request("PUT", "/members/member/points/set", {
            "programId": self.program, "id": member, "points": points,
            "resetPoints": points == 0,
        })

    def url(self, member):
        return f"https://{self.region}.pskt.io/{quote(member, safe='')}"


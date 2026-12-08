import json
import mimetypes
import os

from odoo import http
from odoo.http import request


class AnabtawiEmployeeAppPWA(http.Controller):

    def _static_path(self, *parts):
        module_path = os.path.dirname(os.path.dirname(__file__))
        return os.path.join(module_path, "static", "employee_app", *parts)

    def _serve_index(self):
        with open(self._static_path("index.html"), "r", encoding="utf-8") as file:
            html = file.read()
        return request.make_response(
            html,
            headers=[
                ("Content-Type", "text/html; charset=utf-8"),
                ("Cache-Control", "no-cache"),
            ],
        )

    def _serve_file(self, rel_path):
        full = self._static_path(*rel_path.split("/"))
        if not os.path.isfile(full):
            return None
        content_type = mimetypes.guess_type(full)[0] or "application/octet-stream"
        with open(full, "rb") as file:
            body = file.read()
        cache = "no-cache" if rel_path in ("index.html", "sw.js", "manifest.webmanifest") else "public, max-age=31536000, immutable"
        return request.make_response(
            body,
            headers=[
                ("Content-Type", content_type),
                ("Cache-Control", cache),
            ],
        )

    @http.route(
        ["/employee-portal/extra-hours-approval", "/employee-portal/extra-hours-approval/"],
        type="http", auth="public", website=False, sitemap=False,
    )
    def extra_hours_approval(self, **kwargs):
        """Legacy bookmark: Extra Hours now live in the Approvals tab."""
        return request.redirect("/employee-portal/approvals", local=True)

    @http.route(["/employee-portal", "/employee-portal/"], type="http", auth="public", website=False, sitemap=False)
    def employee_portal(self, **kwargs):
        return self._serve_index()

    @http.route(
        "/employee-portal/<path:asset_path>",
        type="http", auth="public", website=False, sitemap=False,
    )
    def employee_portal_asset(self, asset_path, **kwargs):
        if asset_path in ("manifest.webmanifest", "sw.js"):
            return self._serve_named(asset_path)
        served = self._serve_file(asset_path)
        if served is not None:
            return served
        # Expo Router SPA paths (e.g. /employee-portal/approvals)
        return self._serve_index()

    def _serve_named(self, name):
        if name == "manifest.webmanifest":
            with open(self._static_path("manifest.webmanifest"), "r", encoding="utf-8") as file:
                manifest = json.loads(file.read())
            return request.make_response(
                json.dumps(manifest),
                headers=[
                    ("Content-Type", "application/manifest+json; charset=utf-8"),
                    ("Cache-Control", "no-cache"),
                ],
            )
        with open(self._static_path("sw.js"), "r", encoding="utf-8") as file:
            body = file.read()
        return request.make_response(
            body,
            headers=[
                ("Content-Type", "application/javascript; charset=utf-8"),
                ("Service-Worker-Allowed", "/employee-portal"),
                ("Cache-Control", "no-cache"),
            ],
        )

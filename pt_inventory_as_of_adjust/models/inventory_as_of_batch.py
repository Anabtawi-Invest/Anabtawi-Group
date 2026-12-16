# -*- coding: utf-8 -*-
import base64
import binascii
import csv
import io
import logging
import math
import traceback

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools.float_utils import float_is_zero

_logger = logging.getLogger(__name__)

SKU_HEADERS = {"sku", "barcode", "default_code", "internal_reference", "defaultcode"}
PRODUCT_ID_HEADERS = {"product_id", "productid", "variant_id", "product_variant_id"}
QTY_HEADERS = {"quantity", "qty", "counted", "counted_qty", "count"}
LOCATION_HEADERS = {
    "location",
    "location_name",
    "complete_name",
    "location_id",
    # Odoo export/import style headers (e.g. Google Sheet "Lines/Location")
    "lines/location",
    "lines/location_id",
    "line_ids/location",
    "line_ids/location_id",
    "line_ids/location_id/id",
    "line_ids/location_id/complete_name",
}


class InventoryAsOfBatch(models.Model):
    _name = "inventory.as.of.batch"
    _description = "As-of Inventory Adjustment Batch"
    _order = "create_date desc, id desc"

    name = fields.Char(required=True, copy=False, default="New")
    as_of_datetime = fields.Datetime(
        string="As-of Date",
        required=True,
        help="Date/time used for historical on-hand and for dating inventory moves.",
    )
    location_id = fields.Many2one(
        "stock.location",
        string="Default Location",
        required=True,
        domain="[('usage', 'in', ('internal', 'transit')), '|', ('company_id', '=', False), ('company_id', '=', company_id)]",
        check_company=True,
        help="Used when the CSV has no location column (or blank location).",
    )
    accounting_date = fields.Date(
        string="Accounting Date",
        help="Date for valuation entries. If empty, the as-of date is used.",
    )
    inventory_reason = fields.Char(
        string="Inventory Reason",
        default="As-of Physical Inventory",
    )
    csv_filename = fields.Char()
    csv_file = fields.Binary(string="CSV File", attachment=True)
    csv_attachment_id = fields.Many2one(
        "ir.attachment",
        string="CSV Attachment",
        ondelete="set null",
        copy=False,
    )
    state = fields.Selection(
        selection=[
            ("draft", "Draft"),
            ("ready", "Ready to Review"),
            ("applying", "Applying"),
            ("done", "Done"),
            ("error", "Error"),
        ],
        default="draft",
        required=True,
        index=True,
        copy=False,
    )
    chunk_size = fields.Integer(
        string="Apply Chunk Size",
        default=50,
        help="Number of lines applied per cron tick.",
    )
    line_ids = fields.One2many(
        "inventory.as.of.line",
        "batch_id",
        string="Lines",
    )
    line_count = fields.Integer(compute="_compute_counts", store=True)
    to_apply_count = fields.Integer(compute="_compute_counts", store=True)
    applied_count = fields.Integer(compute="_compute_counts", store=True)
    error_count = fields.Integer(compute="_compute_counts", store=True)
    skip_count = fields.Integer(compute="_compute_counts", store=True)
    progress_percent = fields.Float(
        string="Progress %",
        compute="_compute_counts",
        store=True,
        help="(Applied + Skip + Errors) / Lines × 100.",
    )
    progress_label = fields.Char(
        string="Progress",
        compute="_compute_counts",
        store=True,
    )
    company_id = fields.Many2one(
        "res.company",
        default=lambda self: self.env.company,
        required=True,
    )
    note = fields.Text()

    @api.depends("line_ids.state")
    def _compute_counts(self):
        for batch in self:
            lines = batch.line_ids
            line_count = len(lines)
            applied = len(lines.filtered(lambda l: l.state == "applied"))
            errors = len(lines.filtered(lambda l: l.state == "error"))
            skipped = len(lines.filtered(lambda l: l.state == "skip"))
            to_apply = len(lines.filtered(lambda l: l.state == "to_apply"))
            done = applied + skipped + errors
            batch.line_count = line_count
            batch.to_apply_count = to_apply
            batch.applied_count = applied
            batch.error_count = errors
            batch.skip_count = skipped
            if line_count:
                pct = (done / float(line_count)) * 100.0
                # Floor the bar so it never shows 100% until every line is done
                # (progressbar widget rounds to int; 99.7 would become 100).
                bar_pct = 100.0 if done >= line_count else float(math.floor(pct))
            else:
                pct = 0.0
                bar_pct = 0.0
            batch.progress_percent = bar_pct
            batch.progress_label = _(
                "%(pct).1f%% complete (%(done)s / %(total)s)"
            ) % {"pct": pct, "done": done, "total": line_count}

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name", "New") == "New":
                vals["name"] = _("As-of Inventory %s") % fields.Datetime.now()
        return super().create(vals_list)

    def action_load_recompute_lines(self):
        self.ensure_one()
        if self.state == "applying":
            raise UserError(_("Cannot reload lines while the batch is applying."))
        if not self.csv_file and not self.csv_attachment_id:
            raise UserError(_("Upload a CSV file first."))
        if not self.as_of_datetime:
            raise UserError(_("Set the As-of Date."))
        if not self.location_id:
            raise UserError(_("Set the Default Location."))

        rows = self._parse_csv_rows()
        self.line_ids.unlink()
        line_vals = self._prepare_line_vals_batched(rows)
        if line_vals:
            self.env["inventory.as.of.line"].create(line_vals)
        self.state = "ready"
        return True

    def action_confirm_apply(self):
        self.ensure_one()
        if self.state not in ("ready", "error"):
            raise UserError(_("Load and review lines before confirming apply."))
        to_apply = self.line_ids.filtered(lambda l: l.state == "to_apply")
        if not to_apply:
            raise UserError(_("No lines in 'To Apply' state."))
        # Re-queue previous errors that user left as to_apply only.
        self.state = "applying"
        self._trigger_apply_cron()
        done = self.applied_count + self.skip_count + self.error_count
        total = self.line_count or 0
        pct = (done / float(total) * 100.0) if total else 0.0
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Applying"),
                "message": _(
                    "%(count)s line(s) queued in chunks of %(chunk)s. "
                    "Progress now %(pct).1f%% (%(done)s / %(total)s). "
                    "Use Refresh Progress to update."
                )
                % {
                    "count": len(to_apply),
                    "chunk": self.chunk_size or 50,
                    "pct": pct,
                    "done": done,
                    "total": total,
                },
                "type": "success",
                "sticky": False,
                "next": {
                    "type": "ir.actions.act_window",
                    "res_model": self._name,
                    "res_id": self.id,
                    "view_mode": "form",
                    "views": [(False, "form")],
                    "target": "current",
                },
            },
        }

    def action_reset_draft(self):
        self.ensure_one()
        if self.state == "applying":
            raise UserError(_("Stop applying first or wait until the batch finishes."))
        applied = self.line_ids.filtered(lambda l: l.state == "applied")
        if applied:
            raise UserError(
                _("Cannot reset: %(count)s line(s) already applied.")
                % {"count": len(applied)}
            )
        self.state = "draft"
        return True

    def action_refresh_progress(self):
        """Reload counts from lines and show apply completion percentage."""
        self.ensure_one()
        self.invalidate_recordset(
            [
                "line_count",
                "to_apply_count",
                "applied_count",
                "error_count",
                "skip_count",
                "progress_percent",
                "progress_label",
            ]
        )
        self._compute_counts()
        done = self.applied_count + self.skip_count + self.error_count
        total = self.line_count or 0
        pct = (done / float(total) * 100.0) if total else 0.0
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Apply Progress"),
                "message": _(
                    "%(pct).1f%% complete — %(done)s / %(total)s lines "
                    "(Applied %(applied)s, Skip %(skip)s, Errors %(error)s, "
                    "Remaining %(todo)s)."
                )
                % {
                    "pct": pct,
                    "done": done,
                    "total": total,
                    "applied": self.applied_count,
                    "skip": self.skip_count,
                    "error": self.error_count,
                    "todo": self.to_apply_count,
                },
                "type": "success" if self.to_apply_count == 0 else "info",
                "sticky": False,
                "next": {
                    "type": "ir.actions.act_window",
                    "res_model": self._name,
                    "res_id": self.id,
                    "view_mode": "form",
                    "views": [(False, "form")],
                    "target": "current",
                },
            },
        }

    def action_open_lines(self):
        self.ensure_one()
        action = {
            "type": "ir.actions.act_window",
            "name": _("Review Lines"),
            "res_model": "inventory.as.of.line",
            "view_mode": "list,form",
            "domain": [("batch_id", "=", self.id)],
            "context": {
                "default_batch_id": self.id,
                **{
                    key: value
                    for key, value in self.env.context.items()
                    if key.startswith("search_default_")
                },
            },
        }
        return action

    def _trigger_apply_cron(self):
        cron = self.env.ref(
            "pt_inventory_as_of_adjust.ir_cron_inventory_as_of_apply",
            raise_if_not_found=False,
        )
        if cron:
            cron.sudo()._trigger()

    @api.model
    def _cron_apply_queued_batches(self):
        batch = self.search([("state", "=", "applying")], order="id asc", limit=1)
        if not batch:
            return
        batch._apply_next_chunk()

    def _apply_next_chunk(self):
        self.ensure_one()
        chunk_size = self.chunk_size or 50
        lines = self.line_ids.filtered(lambda l: l.state == "to_apply")[:chunk_size]
        if not lines:
            self.state = "error" if self.error_count else "done"
            return

        accounting_date = self.accounting_date or fields.Date.to_date(self.as_of_datetime)
        inventory_name = self.inventory_reason or "As-of Physical Inventory"
        try:
            # One _apply_inventory for the whole chunk → separate stock.move, one journal entry.
            lines._apply_inventory_adjustments(
                as_of_datetime=self.as_of_datetime,
                accounting_date=accounting_date,
                inventory_name=inventory_name,
            )
        except Exception as exc:
            _logger.exception(
                "As-of inventory apply failed for batch %s lines %s",
                self.id,
                lines.ids,
            )
            lines.filtered(lambda l: l.state == "to_apply").write(
                {
                    "state": "error",
                    "error_message": "%s\n%s" % (exc, traceback.format_exc()),
                }
            )
        self.env.cr.commit()

        remaining = self.line_ids.filtered(lambda l: l.state == "to_apply")
        if remaining:
            self._trigger_apply_cron()
        else:
            has_error = bool(self.line_ids.filtered(lambda l: l.state == "error"))
            self.state = "error" if has_error else "done"

    def _parse_csv_rows(self):
        self.ensure_one()
        raw = self._get_csv_raw_bytes()
        if raw[:2] == b"PK":
            raise UserError(
                _("This looks like an Excel file (.xlsx). Save As CSV (UTF-8) and upload again.")
            )
        text = self._decode_csv_bytes(raw)
        reader = self._csv_dict_reader(text)
        if not reader.fieldnames:
            raise UserError(_("CSV has no header row."))

        header_map = self._map_headers(reader.fieldnames)
        if not header_map.get("sku") and not header_map.get("product_id"):
            raise UserError(
                _(
                    "CSV must include a product column: product_id, sku, barcode, or default_code."
                )
            )
        if not header_map.get("quantity"):
            raise UserError(_("CSV must include a quantity column."))

        rows = []
        for row in reader:
            if not row:
                continue
            product_key = ""
            if header_map.get("product_id"):
                product_key = (row.get(header_map["product_id"]) or "").strip()
            if not product_key and header_map.get("sku"):
                product_key = (row.get(header_map["sku"]) or "").strip()
            qty_raw = (row.get(header_map["quantity"]) or "").strip()
            if not product_key and not qty_raw:
                continue
            location_name = ""
            if header_map.get("location"):
                location_name = (row.get(header_map["location"]) or "").strip()
            rows.append(
                {
                    "product_key": product_key,
                    "match_by_id": bool(header_map.get("product_id")),
                    "quantity": qty_raw,
                    "location": location_name,
                }
            )
        if not rows:
            raise UserError(_("CSV has no data rows."))
        return rows

    def _prepare_line_vals_batched(self, rows):
        """Build line vals with batched product/location/qty lookups."""
        self.ensure_one()
        product_by_key = self._prefetch_products_for_rows(rows)
        location_by_name = self._prefetch_locations_for_rows(rows)

        # Resolve each row's product/location first so we can batch qty reads.
        resolved = []  # (row_number, row, raw_sku, product, location_name, location)
        for idx, row in enumerate(rows, start=1):
            raw_sku = (row.get("product_key") or "").strip()
            location_name = (row.get("location") or "").strip()
            match_by_id = bool(row.get("match_by_id"))
            product = product_by_key.get((raw_sku, match_by_id))
            if product is None:
                product = self.env["product.product"]
            if location_name:
                location = location_by_name.get(location_name)
                if location is None:
                    location = self.env["stock.location"]
            else:
                location = self.location_id
            resolved.append((idx, row, raw_sku, product, location_name, location))

        qty_today_map, qty_as_of_map = self._batch_qty_maps(resolved)

        line_vals = []
        for idx, row, raw_sku, product, location_name, location in resolved:
            line_vals.append(
                self._line_vals_from_resolved(
                    row_number=idx,
                    row=row,
                    raw_sku=raw_sku,
                    product=product,
                    location_name=location_name,
                    location=location,
                    qty_today_map=qty_today_map,
                    qty_as_of_map=qty_as_of_map,
                )
            )
        return line_vals

    def _prefetch_products_for_rows(self, rows):
        """Map (raw_key, match_by_id) -> product recordset (possibly empty)."""
        self.ensure_one()
        Product = self.env["product.product"]
        empty = Product
        result = {}

        keys_match_id = set()
        keys_sku = set()
        for row in rows:
            raw_key = (row.get("product_key") or "").strip()
            if not raw_key:
                continue
            match_by_id = bool(row.get("match_by_id"))
            if match_by_id:
                keys_match_id.add(raw_key)
            else:
                keys_sku.add(raw_key)

        # product_id column (or numeric id when match_by_id)
        id_candidates = []
        for key in keys_match_id:
            try:
                id_candidates.append(int(key))
            except (TypeError, ValueError):
                result[(key, True)] = empty
        if id_candidates:
            found = {p.id: p for p in Product.browse(id_candidates).exists()}
            for key in keys_match_id:
                if (key, True) in result:
                    continue
                try:
                    result[(key, True)] = found.get(int(key), empty)
                except (TypeError, ValueError):
                    result[(key, True)] = empty

        # SKU / barcode / default_code path (also tries numeric id first)
        unresolved = set()
        digit_ids = []
        for key in keys_sku:
            if key.isdigit():
                try:
                    digit_ids.append(int(key))
                except (TypeError, ValueError):
                    unresolved.add(key)
            else:
                unresolved.add(key)
        if digit_ids:
            found_ids = {p.id: p for p in Product.browse(digit_ids).exists()}
            for key in list(keys_sku):
                if not key.isdigit():
                    continue
                try:
                    product = found_ids.get(int(key))
                except (TypeError, ValueError):
                    product = None
                if product:
                    result[(key, False)] = product
                else:
                    unresolved.add(key)

        if unresolved:
            # Exact barcode then exact default_code in two searches.
            by_barcode = {
                p.barcode: p
                for p in Product.search([("barcode", "in", list(unresolved))])
                if p.barcode
            }
            still = set()
            for key in unresolved:
                product = by_barcode.get(key)
                if product:
                    result[(key, False)] = product
                else:
                    still.add(key)

            if still:
                by_code = {
                    p.default_code: p
                    for p in Product.search([("default_code", "in", list(still))])
                    if p.default_code
                }
                still2 = set()
                for key in still:
                    product = by_code.get(key)
                    if product:
                        result[(key, False)] = product
                    else:
                        still2.add(key)

                # Case-insensitive default_code for leftovers (batched OR domain).
                if still2:
                    by_code_ci = {}
                    remaining = list(still2)
                    # Chunk OR domains to keep SQL size reasonable.
                    chunk = 50
                    for i in range(0, len(remaining), chunk):
                        part = remaining[i : i + chunk]
                        domain = ["|"] * (len(part) - 1) if len(part) > 1 else []
                        domain.extend([("default_code", "=ilike", key) for key in part])
                        for product in Product.search(domain):
                            if product.default_code:
                                by_code_ci[product.default_code.casefold()] = product
                    for key in still2:
                        product = by_code_ci.get(key.casefold(), empty)
                        result[(key, False)] = product

        # Ensure every requested key has an entry.
        for row in rows:
            raw_key = (row.get("product_key") or "").strip()
            if not raw_key:
                continue
            match_by_id = bool(row.get("match_by_id"))
            result.setdefault((raw_key, match_by_id), empty)
        return result

    def _prefetch_locations_for_rows(self, rows):
        """Map location name -> location (empty recordset if not found)."""
        self.ensure_one()
        names = {
            (row.get("location") or "").strip()
            for row in rows
            if (row.get("location") or "").strip()
        }
        return {name: self._resolve_location(name) for name in names}

    def _batch_qty_maps(self, resolved):
        """Return ((loc_id, product_id) -> qty_today), ((loc_id, product_id) -> qty_as_of)."""
        self.ensure_one()
        Product = self.env["product.product"]
        by_location = {}
        for _idx, _row, _raw, product, _loc_name, location in resolved:
            if not product or not location:
                continue
            by_location.setdefault(location.id, set()).add(product.id)

        qty_today_map = {}
        qty_as_of_map = {}
        company = self.company_id
        as_of = self.as_of_datetime
        for loc_id, product_ids in by_location.items():
            products = Product.browse(list(product_ids)).with_company(company).with_context(
                location=loc_id,
                company_id=company.id,
            )
            today_res = products._compute_quantities_dict(
                None, None, None, from_date=False, to_date=False
            )
            asof_res = products._compute_quantities_dict(
                None, None, None, from_date=False, to_date=as_of
            )
            for product_id in product_ids:
                qty_today_map[(loc_id, product_id)] = today_res.get(
                    product_id, {}
                ).get("qty_available", 0.0)
                qty_as_of_map[(loc_id, product_id)] = asof_res.get(
                    product_id, {}
                ).get("qty_available", 0.0)
        return qty_today_map, qty_as_of_map

    def _line_vals_from_resolved(
        self,
        row_number,
        row,
        raw_sku,
        product,
        location_name,
        location,
        qty_today_map,
        qty_as_of_map,
    ):
        self.ensure_one()
        error_message = False
        state = "to_apply"
        counted_as_of = 0.0
        qty_as_of = 0.0
        qty_today = 0.0
        correction = 0.0
        counted_to_apply = 0.0

        try:
            counted_as_of = self._parse_quantity(row.get("quantity"))
        except UserError as exc:
            state = "error"
            error_message = str(exc)

        if not product:
            state = "error"
            error_message = _("Product not found for '%s'") % raw_sku
        elif location_name and not location:
            state = "error"
            error_message = _(
                "Location not found for '%(loc)s'. "
                "Use the full location path (e.g. Salt 1/Stock), or leave blank to use Default Location."
            ) % {"loc": location_name}
        elif not location:
            state = "error"
            error_message = _("Location not found.")
        elif state != "error":
            qty_today = qty_today_map.get((location.id, product.id), 0.0)
            qty_as_of = qty_as_of_map.get((location.id, product.id), 0.0)
            correction = counted_as_of - qty_as_of
            counted_to_apply = qty_today + correction
            rounding = product.uom_id.rounding
            if float_is_zero(correction, precision_rounding=rounding):
                state = "skip"

        return {
            "batch_id": self.id,
            "row_number": row_number,
            "raw_sku": raw_sku,
            "product_id": product.id if product else False,
            "location_id": location.id if location else self.location_id.id,
            "counted_as_of": counted_as_of,
            "qty_as_of": qty_as_of,
            "qty_today": qty_today,
            "correction": correction,
            "counted_to_apply": counted_to_apply,
            "state": state,
            "error_message": error_message,
        }

    def _prepare_line_vals(self, row_number, row):
        """Single-row helper (tests / fallback). Prefer batched load path."""
        self.ensure_one()
        vals = self._prepare_line_vals_batched([row])[0]
        vals["row_number"] = row_number
        return vals

    def _resolve_product(self, raw_key, match_by_id=False):
        if not raw_key:
            return self.env["product.product"]
        Product = self.env["product.product"]
        if match_by_id or raw_key.isdigit():
            try:
                product = Product.browse(int(raw_key))
                if product.exists():
                    return product
            except (TypeError, ValueError):
                pass
            if match_by_id:
                return Product
        product = Product.search([("barcode", "=", raw_key)], limit=1)
        if product:
            return product
        product = Product.search([("default_code", "=", raw_key)], limit=1)
        if product:
            return product
        return Product.search([("default_code", "=ilike", raw_key)], limit=1)

    def _company_location_domain(self, extra_domain=None):
        """Restrict locations to the batch company (or shared company-less locs)."""
        self.ensure_one()
        domain = [
            "|",
            ("company_id", "=", False),
            ("company_id", "=", self.company_id.id),
        ]
        if extra_domain:
            domain = list(extra_domain) + domain
        return domain

    def _resolve_location(self, location_name):
        self.ensure_one()
        if not location_name:
            return self.location_id
        Location = self.env["stock.location"]
        base = self._company_location_domain(
            [("usage", "in", ("internal", "transit"))]
        )
        # Exact complete name (preferred): "Salt 1/Stock"
        location = Location.search(
            [("complete_name", "=", location_name)] + base,
            limit=1,
        )
        if location:
            return location
        # Ends-with match helps when sheet has short or slightly different path.
        location = Location.search(
            [("complete_name", "=ilike", "%%%s" % location_name)] + base,
            limit=1,
        )
        if location:
            return location
        location = Location.search(
            [("complete_name", "ilike", location_name)] + base,
            limit=1,
        )
        if location:
            return location
        location = Location.search(
            [("name", "=", location_name)] + base,
            limit=1,
        )
        if location:
            return location
        # External id / xml id style (rare in sheets)
        if "." in location_name and "/" not in location_name:
            try:
                return self.env.ref(location_name)
            except ValueError:
                pass
        _logger.warning(
            "As-of CSV location not found: %r (batch=%s company=%s) → using default %s",
            location_name,
            self.id,
            self.company_id.display_name,
            self.location_id.complete_name,
        )
        return self.env["stock.location"]

    @api.model
    def _parse_quantity(self, value):
        if value in (None, False, ""):
            raise UserError(_("Missing quantity."))
        if isinstance(value, (int, float)):
            return float(value)
        text = str(value).strip().replace(",", "")
        try:
            return float(text)
        except ValueError as exc:
            raise UserError(_("Invalid quantity: %s") % value) from exc

    @api.model
    def _normalize_header(self, name):
        """Normalize CSV header: 'Lines/Location' -> 'lines/location'."""
        key = str(name or "").strip().lower()
        key = key.replace(" ", "_").replace("\\", "/")
        while "__" in key:
            key = key.replace("__", "_")
        return key

    @api.model
    def _map_headers(self, fieldnames):
        mapping = {}
        for name in fieldnames or []:
            if not name:
                continue
            key = self._normalize_header(name)
            # Also accept bare last segment: "foo/location" -> try "location"
            last = key.rsplit("/", 1)[-1]
            if key in PRODUCT_ID_HEADERS or last in PRODUCT_ID_HEADERS:
                if "product_id" not in mapping:
                    mapping["product_id"] = name
            elif key in SKU_HEADERS or last in SKU_HEADERS:
                if "sku" not in mapping:
                    mapping["sku"] = name
            elif key in QTY_HEADERS or last in QTY_HEADERS:
                if "quantity" not in mapping:
                    mapping["quantity"] = name
            elif key in LOCATION_HEADERS or last in LOCATION_HEADERS:
                if "location" not in mapping:
                    mapping["location"] = name
        return mapping

    def _get_csv_raw_bytes(self):
        self.ensure_one()
        if self.csv_file:
            raw = self.csv_file
            if isinstance(raw, bytes):
                try:
                    return base64.b64decode(raw, validate=False)
                except (binascii.Error, ValueError):
                    return raw
            if isinstance(raw, str):
                try:
                    return base64.b64decode(raw, validate=False)
                except (binascii.Error, ValueError):
                    return raw.encode("utf-8")
        if self.csv_attachment_id:
            att = self.csv_attachment_id
            raw = att.raw
            if raw:
                return raw if isinstance(raw, bytes) else base64.b64decode(raw)
            if att.datas:
                return base64.b64decode(att.datas)
        raise UserError(_("Upload a CSV file first."))

    @api.model
    def _decode_csv_bytes(self, raw):
        if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
            try:
                return raw.decode("utf-16")
            except UnicodeDecodeError:
                pass
        for encoding in (
            "utf-8-sig",
            "utf-8",
            "utf-16",
            "utf-16-le",
            "utf-16-be",
            "cp1256",
            "cp1252",
            "latin-1",
        ):
            try:
                text = raw.decode(encoding)
                if encoding.startswith("utf-8") and text.count("\x00") > max(4, len(text) // 20):
                    continue
                return text
            except UnicodeDecodeError:
                continue
        return raw.decode("utf-8", errors="replace")

    @api.model
    def _csv_dict_reader(self, text):
        best_delimiter = ","
        best_cols = 0
        for delimiter in (",", ";", "\t", "|"):
            reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
            if not reader.fieldnames:
                continue
            ncol = len([name for name in reader.fieldnames if name and str(name).strip()])
            if ncol > best_cols:
                best_cols = ncol
                best_delimiter = delimiter
        return csv.DictReader(io.StringIO(text), delimiter=best_delimiter)

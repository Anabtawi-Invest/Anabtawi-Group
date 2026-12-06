import json
import logging
import math
import re

import requests

from odoo import _, api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

START_WORDS = {"menu", "start", "hi", "hello", "منيو", "ابدأ"}
BRANCH_WORDS = {"branches", "branch", "فروع", "الفروع", "فرع"}


def _haversine_km(lat1, lng1, lat2, lng2):
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlmb = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlmb / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(a))


class WhatsappPosConversation(models.Model):
    _name = "whatsapp.pos.conversation"
    _description = "WhatsApp POS Conversation"

    phone_number = fields.Char(required=True, index=True)
    partner_id = fields.Many2one("res.partner", ondelete="set null")
    state = fields.Selection(
        [
            ("idle", "Idle"),
            ("awaiting_location", "Awaiting Location"),
            ("awaiting_branch", "Awaiting Branch"),
            ("awaiting_branch_confirm", "Awaiting Branch Confirmation"),
            ("awaiting_category", "Awaiting Category"),
            ("awaiting_product", "Awaiting Product"),
            ("awaiting_quantity", "Awaiting Quantity"),
            ("awaiting_next_action", "Awaiting Next Action"),
        ],
        default="idle",
        required=True,
    )
    selected_category_id = fields.Many2one("pos.category", ondelete="set null")
    selected_product_id = fields.Many2one("product.product", ondelete="set null")
    pos_config_id = fields.Many2one("pos.config", string="Branch POS", ondelete="set null")
    customer_latitude = fields.Float(digits=(10, 7))
    customer_longitude = fields.Float(digits=(10, 7))
    cart_json = fields.Text(default="[]")
    menu_map_json = fields.Text(default="{}")
    last_message_at = fields.Datetime()

    _sql_constraints = [
        ("phone_unique", "unique(phone_number)", "Phone conversation already exists."),
    ]

    def get_cart_lines(self):
        self.ensure_one()
        try:
            data = json.loads(self.cart_json or "[]")
        except Exception:
            data = []
        return data if isinstance(data, list) else []

    def set_cart_lines(self, lines):
        self.ensure_one()
        self.cart_json = json.dumps(lines or [])

    def get_menu_map(self):
        self.ensure_one()
        try:
            data = json.loads(self.menu_map_json or "{}")
        except Exception:
            data = {}
        if isinstance(data, dict) and "items" in data:
            kind = data.get("kind") or ""
            items = data.get("items") if isinstance(data.get("items"), dict) else {}
            return {"kind": kind, "items": items}
        if isinstance(data, dict):
            # Backward compatibility with old plain map format.
            return {"kind": "product", "items": data}
        return {"kind": "", "items": {}}

    def set_menu_map(self, mapping, kind="product"):
        self.ensure_one()
        self.menu_map_json = json.dumps({"kind": kind, "items": mapping or {}})


class WhatsappPosMessageLog(models.Model):
    _name = "whatsapp.pos.message.log"
    _description = "WhatsApp Incoming Message Log"
    _order = "id desc"

    meta_message_id = fields.Char(required=True, index=True)
    phone_number = fields.Char(required=True)
    payload = fields.Text()

    _sql_constraints = [
        ("meta_message_id_unique", "unique(meta_message_id)", "Message already processed."),
    ]


class WhatsappPosDebugLog(models.Model):
    _name = "whatsapp.pos.debug.log"
    _description = "WhatsApp POS Debug Log"
    _order = "id desc"

    source = fields.Char(required=True)
    level = fields.Selection(
        [("info", "Info"), ("warning", "Warning"), ("error", "Error")],
        default="info",
        required=True,
    )
    message = fields.Char(required=True)
    payload = fields.Text()


class WhatsappPosOrder(models.Model):
    _name = "whatsapp.pos.order"
    _description = "WhatsApp POS Order"
    _inherit = ["mail.thread"]
    _order = "id desc"

    name = fields.Char(default="New", readonly=True, copy=False)
    company_id = fields.Many2one(
        "res.company", required=True, default=lambda self: self.env.company, index=True
    )
    partner_id = fields.Many2one("res.partner", required=True, tracking=True)
    phone_number = fields.Char(required=True, tracking=True)
    state = fields.Selection(
        [
            ("draft", "Draft"),
            ("ready_for_pos", "Ready For POS"),
            ("loaded", "Loaded in POS"),
            ("cancelled", "Cancelled"),
        ],
        default="draft",
        required=True,
        tracking=True,
    )
    line_ids = fields.One2many("whatsapp.pos.order.line", "order_id", copy=True)
    pos_config_id = fields.Many2one("pos.config", tracking=True)
    pos_session_id = fields.Many2one("pos.session", tracking=True)
    total_amount = fields.Float(compute="_compute_total_amount", store=True)
    source_channel = fields.Selection(
        [("whatsapp", "WhatsApp")], default="whatsapp", required=True
    )
    note = fields.Text()
    customer_latitude = fields.Float(digits=(10, 7))
    customer_longitude = fields.Float(digits=(10, 7))
    customer_location_url = fields.Char(compute="_compute_customer_location_url")
    branch_distance_km = fields.Float(string="Distance to Branch (km)", digits=(10, 2))

    @api.depends("line_ids.subtotal")
    def _compute_total_amount(self):
        for rec in self:
            rec.total_amount = sum(rec.line_ids.mapped("subtotal"))

    @api.depends("customer_latitude", "customer_longitude")
    def _compute_customer_location_url(self):
        for rec in self:
            if rec.customer_latitude or rec.customer_longitude:
                rec.customer_location_url = (
                    f"https://maps.google.com/?q={rec.customer_latitude},{rec.customer_longitude}"
                )
            else:
                rec.customer_location_url = False

    @api.model_create_multi
    def create(self, vals_list):
        seq = self.env["ir.sequence"]
        for vals in vals_list:
            if vals.get("name", "New") == "New":
                vals["name"] = seq.next_by_code("whatsapp.pos.order") or "WA-ORDER"
        return super().create(vals_list)

    def action_mark_loaded(self, pos_session_id=False):
        for rec in self:
            values = {"state": "loaded"}
            if pos_session_id:
                values["pos_session_id"] = pos_session_id
            rec.write(values)
        return True

    @api.model
    def mark_order_loaded(self, order_id, pos_session_id=False):
        order = self.browse(int(order_id))
        if not order.exists():
            self._log_debug(
                "pos.server",
                "warning",
                f"mark_order_loaded called with missing order_id={order_id}",
            )
            return False
        order.action_mark_loaded(pos_session_id=pos_session_id or False)
        self._log_debug(
            "pos.server",
            "info",
            f"Order marked loaded id={order.id} session={pos_session_id or ''}",
        )
        return True

    @api.model
    def fetch_pending_for_pos(self, pos_config_id=False, limit=10):
        domain = [("state", "=", "ready_for_pos")]
        if pos_config_id:
            pos_config = self.env["pos.config"].sudo().browse(int(pos_config_id)).exists()
            domain += [("pos_config_id", "in", [False, int(pos_config_id)])]
            if pos_config and pos_config.company_id:
                domain += [("company_id", "=", pos_config.company_id.id)]
        orders = self.search(domain, order="id asc", limit=limit)
        self._log_debug(
            "pos.server",
            "info",
            f"fetch_pending_for_pos cfg={pos_config_id} returned={len(orders)}",
            [o.id for o in orders],
        )
        return [order._serialize_for_pos() for order in orders]

    def _serialize_for_pos(self):
        self.ensure_one()
        return {
            "id": self.id,
            "name": self.name,
            "phone_number": self.phone_number,
            "partner_id": self.partner_id.id,
            "partner_name": self.partner_id.name,
            "total_amount": self.total_amount,
            "pos_config_id": self.pos_config_id.id if self.pos_config_id else False,
            "location_url": self.customer_location_url or False,
            "branch_distance_km": self.branch_distance_km,
            "line_ids": [
                {
                    "id": line.id,
                    "product_id": line.product_id.id,
                    "product_name": line.product_id.display_name,
                    "qty": line.qty,
                    "price_unit": line.price_unit,
                }
                for line in self.line_ids
            ],
        }

    @api.model
    def receive_meta_webhook_payload(self, payload):
        if not self._is_webhook_enabled():
            self._log_debug("meta.webhook", "warning", "Webhook disabled", payload)
            return {"status": "disabled"}

        self._log_debug("meta.webhook", "info", "Meta webhook payload received", payload)
        entries = payload.get("entry", []) if isinstance(payload, dict) else []
        for entry in entries:
            for change in entry.get("changes", []):
                value = change.get("value", {})
                messages = value.get("messages", [])
                for message in messages:
                    self._process_single_incoming_message(message)
        return {"status": "ok"}

    @api.model
    def receive_twilio_webhook_payload(self, payload):
        if not self._is_webhook_enabled():
            self._log_debug("twilio.webhook", "warning", "Webhook disabled", payload)
            return {"status": "disabled"}
        self._log_debug("twilio.webhook", "info", "Twilio webhook payload received", payload)
        message_sid = payload.get("MessageSid") or payload.get("SmsSid")
        incoming_phone = payload.get("From")
        body = payload.get("Body", "")
        if not message_sid or not incoming_phone:
            self._log_debug(
                "twilio.webhook",
                "warning",
                "Ignoring payload without MessageSid/SmsSid or From",
                payload,
            )
            return {"status": "ignored"}
        phone = self._normalize_twilio_phone(incoming_phone)
        if payload.get("Latitude") and payload.get("Longitude"):
            pseudo_message = {
                "id": message_sid,
                "from": phone,
                "type": "location",
                "location": {
                    "latitude": payload.get("Latitude"),
                    "longitude": payload.get("Longitude"),
                    "address": payload.get("Address"),
                    "name": payload.get("Label"),
                },
            }
        else:
            pseudo_message = {
                "id": message_sid,
                "from": phone,
                "type": "text",
                "text": {"body": body},
            }
        self._process_single_incoming_message(pseudo_message)
        return {"status": "ok"}

    @api.model
    def _process_single_incoming_message(self, message):
        phone = message.get("from")
        msg_id = message.get("id")
        if not phone or not msg_id:
            self._log_debug(
                "message.process",
                "warning",
                "Incoming message missing phone or id",
                message,
            )
            return

        if self.env["whatsapp.pos.message.log"].sudo().search_count(
            [("meta_message_id", "=", msg_id)]
        ):
            self._log_debug("message.process", "info", f"Duplicate message skipped: {msg_id}", message)
            return

        self.env["whatsapp.pos.message.log"].sudo().create(
            {
                "meta_message_id": msg_id,
                "phone_number": phone,
                "payload": json.dumps(message),
            }
        )

        conversation = self._get_or_create_conversation(phone)
        conversation.last_message_at = fields.Datetime.now()

        text_value = self._extract_text_message(message)
        action_id = self._extract_action_id(message)
        location = self._extract_location(message)
        try:
            self._route_conversation_input(conversation, text_value, action_id, location)
        except Exception as error:
            _logger.exception("Failed to route incoming WhatsApp message: %s", error)
            self._log_debug(
                "message.route",
                "error",
                f"Route failed: {error}",
                {"message": message, "text": text_value, "action_id": action_id},
            )
            self._send_text(
                conversation.phone_number,
                _("Sorry, we could not process your request now. Please send 'menu' again."),
            )

    @api.model
    def _route_conversation_input(self, conversation, text_value, action_id, location=False):
        lowered = (text_value or "").strip().lower()
        normalized_no_space = lowered.replace(" ", "")

        if location:
            self._handle_customer_location(conversation, *location)
            return

        if lowered in START_WORDS:
            if conversation.pos_config_id:
                self._send_category_menu(conversation)
            else:
                self._start_new_order(conversation)
            return

        if lowered in BRANCH_WORDS:
            self._send_branch_list(conversation)
            return

        if lowered.isdigit():
            menu_map = conversation.get_menu_map()
            items = menu_map.get("items", {})
            kind = menu_map.get("kind")
            mapped_value = items.get(lowered)
            if mapped_value and conversation.state == "awaiting_category" and kind == "category":
                action_id = f"cat_{mapped_value}"
            elif mapped_value and conversation.state == "awaiting_product" and kind == "product":
                action_id = f"prod_{mapped_value}"
            elif mapped_value and conversation.state == "awaiting_branch" and kind == "branch":
                action_id = f"branch_{mapped_value}"

        if conversation.state == "awaiting_next_action" and lowered in {"1", "2", "3"}:
            action_id = {"1": "add_more", "2": "submit_order", "3": "cancel_order"}[lowered]

        if conversation.state == "awaiting_branch_confirm" and lowered in {"1", "2"}:
            action_id = {"1": "branch_ok", "2": "branch_other"}[lowered]

        if not action_id and lowered:
            # Twilio usually delivers only plain text replies.
            if normalized_no_space.startswith(("prod_", "branch_")):
                action_id = normalized_no_space
            elif lowered.startswith("qty_"):
                action_id = lowered
            elif lowered in {"add_more", "submit_order", "cancel_order"}:
                action_id = lowered

        if action_id == "branch_ok":
            if conversation.pos_config_id:
                self._send_category_menu(conversation)
            else:
                self._start_new_order(conversation)
            return

        if action_id == "branch_other":
            self._send_branch_list(conversation)
            return

        if action_id and action_id.startswith("branch_"):
            match = re.search(r"branch_(\d+)", action_id)
            branch = False
            if match:
                config_id = int(match.group(1))
                branch = next(
                    (b for b in self._get_open_branches() if b["pos_config"].id == config_id),
                    False,
                )
            if not branch:
                self._send_text(conversation.phone_number, _("This branch is not available now."))
                self._send_branch_list(conversation)
                return
            conversation.pos_config_id = branch["pos_config"].id
            self._send_text(
                conversation.phone_number,
                _("Your order will be delivered from %s.") % branch["name"],
            )
            self._send_category_menu(conversation)
            return

        if action_id and action_id.startswith("cat_"):
            try:
                match = re.search(r"cat_(\d+)", action_id)
                if not match:
                    raise ValueError("No category id in action")
                category_id = int(match.group(1))
            except Exception:
                self._send_text(conversation.phone_number, _("Invalid category selection."))
                return
            category = self.env["pos.category"].browse(category_id)
            if not category.exists():
                self._send_text(conversation.phone_number, _("Selected category not found."))
                return
            conversation.selected_category_id = category.id
            self._send_products_for_category(conversation, category)
            return

        if action_id and action_id.startswith("prod_"):
            try:
                match = re.search(r"prod_(\d+)", action_id)
                if not match:
                    raise ValueError("No product id in action")
                product_id = int(match.group(1))
            except Exception:
                self._send_text(conversation.phone_number, _("Invalid product selection."))
                return
            product = self.env["product.product"].browse(product_id)
            if not product.exists():
                self._send_text(conversation.phone_number, _("Selected product not found."))
                return
            conversation.write(
                {"selected_product_id": product.id, "state": "awaiting_quantity"}
            )
            self._send_quantity_prompt(conversation, product)
            return

        if action_id and action_id.startswith("qty_"):
            qty_token = action_id.split("_")[1]
            if qty_token == "other":
                self._send_text(
                    conversation.phone_number,
                    _("Please send quantity as a number, for example: 2"),
                )
                return
            quantity = int(qty_token)
            self._add_current_selection_to_cart(conversation, quantity)
            return

        if action_id == "add_more":
            self._send_category_menu(conversation)
            return

        if action_id == "submit_order":
            self._finalize_whatsapp_order(conversation)
            return

        if action_id == "cancel_order":
            conversation.write(
                {
                    "state": "idle",
                    "selected_category_id": False,
                    "selected_product_id": False,
                    "pos_config_id": False,
                    "customer_latitude": 0.0,
                    "customer_longitude": 0.0,
                    "cart_json": "[]",
                    "menu_map_json": "{}",
                }
            )
            self._send_text(conversation.phone_number, _("Order cancelled. Send 'menu' to start again."))
            return

        if conversation.state == "awaiting_quantity" and lowered.isdigit():
            qty_value = int(lowered)
            if qty_value <= 0:
                self._send_text(conversation.phone_number, _("Quantity must be greater than zero."))
                return
            self._add_current_selection_to_cart(conversation, qty_value)
            return

        if conversation.state == "awaiting_location":
            self._send_branch_list(conversation)
            return

        if conversation.state == "idle":
            self._send_text(
                conversation.phone_number,
                "حلويات العنبتاوي ترحب بكم\nاكتب menu لتصلك قائمة الأصناف",
            )
            return

        self._send_text(
            conversation.phone_number,
            _("Send 'menu' to browse products and place your order."),
        )

    @api.model
    def _add_current_selection_to_cart(self, conversation, qty):
        product = conversation.selected_product_id
        if not product:
            self._send_text(conversation.phone_number, _("Please pick a product first."))
            self._send_product_menu(conversation)
            return

        cart = conversation.get_cart_lines()
        existing = next((line for line in cart if line["product_id"] == product.id), None)
        if existing:
            existing["qty"] += qty
        else:
            cart.append(
                {
                    "product_id": product.id,
                    "name": product.display_name,
                    "qty": qty,
                    "price_unit": product.lst_price,
                }
            )
        conversation.set_cart_lines(cart)
        conversation.state = "awaiting_next_action"
        conversation.selected_product_id = False
        self._send_next_action_buttons(conversation)

    @api.model
    def _finalize_whatsapp_order(self, conversation):
        cart = conversation.get_cart_lines()
        if not cart:
            self._send_text(
                conversation.phone_number,
                _("Your cart is empty. Send 'menu' to choose products."),
            )
            return

        partner = conversation.partner_id or self._get_or_create_partner(conversation.phone_number)
        pos_config = conversation.pos_config_id or self._find_target_pos_config()
        target_company_id = (
            pos_config.company_id.id if pos_config and pos_config.company_id else self.env.company.id
        )
        has_location = bool(conversation.customer_latitude or conversation.customer_longitude)
        branch = next(
            (b for b in self._get_branches() if pos_config and b["pos_config"] == pos_config),
            False,
        )
        distance = 0.0
        if has_location and branch and branch["has_coordinates"]:
            distance = _haversine_km(
                branch["latitude"],
                branch["longitude"],
                conversation.customer_latitude,
                conversation.customer_longitude,
            )
        order_vals = {
            "partner_id": partner.id,
            "phone_number": conversation.phone_number,
            "state": "ready_for_pos",
            "pos_config_id": pos_config.id if pos_config else False,
            "company_id": target_company_id,
            "customer_latitude": conversation.customer_latitude,
            "customer_longitude": conversation.customer_longitude,
            "branch_distance_km": distance,
            "line_ids": [
                (
                    0,
                    0,
                    {
                        "product_id": line["product_id"],
                        "qty": line["qty"],
                        "price_unit": line["price_unit"],
                    },
                )
                for line in cart
            ],
        }
        order = self.create(order_vals)
        self._log_debug(
            "order.create",
            "info",
            f"WhatsApp order created id={order.id} state={order.state}",
            {
                "conversation_phone": conversation.phone_number,
                "line_count": len(cart),
                "pos_config_id": order.pos_config_id.id if order.pos_config_id else False,
            },
        )
        self._notify_pos_new_order(order)

        conversation.write(
            {
                "state": "idle",
                "selected_product_id": False,
                "pos_config_id": False,
                "customer_latitude": 0.0,
                "customer_longitude": 0.0,
                "cart_json": "[]",
            }
        )
        if branch:
            confirmation = _("Order %s received. It will be delivered from %s.") % (order.name, branch["name"])
        else:
            confirmation = _("Order received. It has been sent to the POS session.")
        self._send_text(conversation.phone_number, confirmation)

    @api.model
    def _get_or_create_conversation(self, phone):
        conv = self.env["whatsapp.pos.conversation"].sudo().search(
            [("phone_number", "=", phone)], limit=1
        )
        if conv:
            if not conv.partner_id:
                conv.partner_id = self._get_or_create_partner(phone).id
            return conv
        partner = self._get_or_create_partner(phone)
        return self.env["whatsapp.pos.conversation"].sudo().create(
            {
                "phone_number": phone,
                "partner_id": partner.id,
            }
        )

    @api.model
    def _get_or_create_partner(self, phone):
        partner_model = self.env["res.partner"].sudo()
        partner_fields = partner_model._fields

        search_domain = []
        if "mobile" in partner_fields and "phone" in partner_fields:
            search_domain = ["|", ("mobile", "=", phone), ("phone", "=", phone)]
        elif "mobile" in partner_fields:
            search_domain = [("mobile", "=", phone)]
        elif "phone" in partner_fields:
            search_domain = [("phone", "=", phone)]

        partner = partner_model.search(search_domain, limit=1) if search_domain else partner_model.browse()
        if partner:
            return partner

        create_vals = {"name": f"WhatsApp {phone}"}
        if "mobile" in partner_fields:
            create_vals["mobile"] = phone
        elif "phone" in partner_fields:
            create_vals["phone"] = phone

        return partner_model.create(create_vals)

    @api.model
    def _find_target_pos_config(self):
        icp = self.env["ir.config_parameter"].sudo()
        default_config_id = icp.get_param("custom_whatsapp_pos_connector.default_pos_config_id")
        pos_config = False
        if default_config_id:
            pos_config = self.env["pos.config"].browse(int(default_config_id)).exists()
        if not pos_config:
            opened_session = self.env["pos.session"].search(
                [("state", "=", "opened"), ("company_id", "=", self.env.company.id)],
                order="id desc",
                limit=1,
            )
            pos_config = opened_session.config_id if opened_session else False
        return pos_config

    @api.model
    def _notify_pos_new_order(self, order):
        payload = order._serialize_for_pos()
        self.env["bus.bus"]._sendone(
            "custom_whatsapp_pos_orders",
            "custom_whatsapp_pos_new_order",
            payload,
        )
        self._log_debug(
            "pos.server",
            "info",
            f"bus notification sent for order={order.id}",
            payload,
        )

    @api.model
    def log_pos_client_event(self, event_name, payload=None, level="info"):
        self._log_debug(
            "pos.client",
            level if level in {"info", "warning", "error"} else "info",
            str(event_name or "event"),
            payload,
        )
        return True

    @api.model
    def _get_branches(self):
        """Branches configured on Work Locations (coordinates and POS Branch come from other modules)."""
        location_model = self.env["hr.work.location"].sudo()
        required_fields = {"pos_config_id", "attendance_geo_latitude", "attendance_geo_longitude"}
        if not required_fields.issubset(location_model._fields):
            return []
        branches = []
        seen_config_ids = set()
        locations = location_model.search(
            [("pos_config_id", "!=", False), ("whatsapp_accept_orders", "=", True)],
            order="name",
        )
        for location in locations:
            if location.pos_config_id.id in seen_config_ids:
                continue
            seen_config_ids.add(location.pos_config_id.id)
            latitude = location.attendance_geo_latitude
            longitude = location.attendance_geo_longitude
            branches.append(
                {
                    "name": location.name,
                    "pos_config": location.pos_config_id,
                    "latitude": latitude,
                    "longitude": longitude,
                    "has_coordinates": bool(latitude or longitude),
                    "radius_km": location.whatsapp_delivery_radius_km,
                }
            )
        return branches

    @api.model
    def _get_open_branches(self, latitude=None, longitude=None):
        """Configured branches with an opened POS session, nearest first when a location is given."""
        branches = self._get_branches()
        if not branches:
            return []
        open_config_ids = set(
            self.env["pos.session"]
            .sudo()
            .search(
                [
                    ("state", "=", "opened"),
                    ("config_id", "in", [b["pos_config"].id for b in branches]),
                ]
            )
            .config_id.ids
        )
        open_branches = [b for b in branches if b["pos_config"].id in open_config_ids]
        if latitude is None or longitude is None:
            return open_branches
        for branch in open_branches:
            branch["distance_km"] = (
                _haversine_km(branch["latitude"], branch["longitude"], latitude, longitude)
                if branch["has_coordinates"]
                else None
            )
        return sorted(
            open_branches,
            key=lambda b: (b["distance_km"] is None, b["distance_km"] or 0.0),
        )

    @api.model
    def _start_new_order(self, conversation):
        if not self._get_branches():
            self._send_category_menu(conversation)
            return
        conversation.write(
            {
                "pos_config_id": False,
                "customer_latitude": 0.0,
                "customer_longitude": 0.0,
                "selected_category_id": False,
                "selected_product_id": False,
            }
        )
        if not self._get_open_branches():
            conversation.state = "idle"
            self._send_text(
                conversation.phone_number,
                _("Sorry, none of our branches is taking orders right now. Please try again later."),
            )
            return
        conversation.state = "awaiting_location"
        self._send_location_request(conversation)

    @api.model
    def _handle_customer_location(self, conversation, latitude, longitude):
        conversation.write({"customer_latitude": latitude, "customer_longitude": longitude})
        if not self._get_branches():
            self._send_category_menu(conversation)
            return
        branches = self._get_open_branches(latitude, longitude)
        in_range = [
            b
            for b in branches
            if b["distance_km"] is not None
            and (not b["radius_km"] or b["distance_km"] <= b["radius_km"])
        ]
        if not in_range:
            self._send_text(
                conversation.phone_number,
                _("Sorry, none of our branches delivers to your location right now."),
            )
            self._send_branch_list(conversation)
            return
        nearest = in_range[0]
        conversation.write({"pos_config_id": nearest["pos_config"].id, "state": "awaiting_branch_confirm"})
        body = _("Your order will be delivered from %s (%.1f km away).") % (
            nearest["name"],
            nearest["distance_km"],
        )
        if self._get_provider() == "twilio":
            self._send_text(
                conversation.phone_number,
                f"{body}\n1) {_('Continue')}\n2) {_('Choose another branch')}",
            )
            return
        self._send_buttons(
            conversation.phone_number,
            body,
            [
                {"id": "branch_ok", "title": _("Continue")},
                {"id": "branch_other", "title": _("Other branch")},
            ],
        )

    @api.model
    def _send_branch_list(self, conversation):
        has_location = bool(conversation.customer_latitude or conversation.customer_longitude)
        if has_location:
            branches = self._get_open_branches(conversation.customer_latitude, conversation.customer_longitude)
        else:
            branches = self._get_open_branches()
        if not branches:
            conversation.state = "idle"
            self._send_text(
                conversation.phone_number,
                _("Sorry, none of our branches is taking orders right now. Please try again later."),
            )
            return

        menu_map = {}
        lines = []
        rows = []
        for index, branch in enumerate(branches, start=1):
            menu_map[str(index)] = branch["pos_config"].id
            distance = branch.get("distance_km")
            distance_text = _("%.1f km") % distance if distance is not None else ""
            lines.append(f"{index}) {branch['name']}" + (f" - {distance_text}" if distance_text else ""))
            rows.append(
                {
                    "id": f"branch_{branch['pos_config'].id}",
                    "title": branch["name"][:24],
                    "description": distance_text,
                }
            )
        conversation.state = "awaiting_branch"
        conversation.set_menu_map(menu_map, kind="branch")

        if self._get_provider() == "twilio" or len(rows) > 10:
            text_menu = _("Please choose a branch by number:\n%s") % "\n".join(lines)
            self._send_text(conversation.phone_number, text_menu[:1500])
            return
        self._send_list(
            conversation.phone_number,
            _("Please choose a branch:"),
            _("Branches"),
            rows,
        )

    @api.model
    def _send_location_request(self, conversation):
        if self._get_provider() == "twilio":
            self._send_text(
                conversation.phone_number,
                _(
                    "Please share your delivery location: tap 📎 then Location, then send your current location.\n"
                    "Or send 'branches' to choose a branch yourself."
                ),
            )
            return
        self._send_meta_message(
            {
                "messaging_product": "whatsapp",
                "recipient_type": "individual",
                "to": conversation.phone_number,
                "type": "interactive",
                "interactive": {
                    "type": "location_request_message",
                    "body": {
                        "text": _(
                            "Please share your delivery location so we can find the nearest branch.\n"
                            "Or send 'branches' to choose a branch yourself."
                        )
                    },
                    "action": {"name": "send_location"},
                },
            }
        )

    @api.model
    def _send_category_menu(self, conversation):
        if not conversation.pos_config_id and self._get_branches():
            self._start_new_order(conversation)
            return
        templates = self.env["product.template"].search(
            [("available_in_pos", "=", True), ("sale_ok", "=", True), ("active", "=", True)],
            limit=200,
        )
        categories = templates.mapped("pos_categ_ids")
        if not categories:
            categories = self.env["pos.category"].search([], limit=10)
        pos_config = conversation.pos_config_id
        if pos_config and pos_config.limit_categories and pos_config.iface_available_categ_ids:
            categories = categories & pos_config.iface_available_categ_ids
        categories = categories[:10]
        if not categories:
            self._send_text(
                conversation.phone_number,
                _("No POS categories available now. Please try later."),
            )
            return

        provider = self._get_provider()
        menu_map = {}
        buttons = []
        for index, category in enumerate(categories, start=1):
            menu_map[str(index)] = category.id
            buttons.append({"id": f"cat_{category.id}", "title": (category.display_name or category.name)[:20]})
        conversation.write({"state": "awaiting_category", "selected_category_id": False, "selected_product_id": False})
        conversation.set_menu_map(menu_map, kind="category")

        if provider == "twilio":
            lines = []
            for index, category in enumerate(categories, start=1):
                lines.append(f"{index}) {category.display_name or category.name}")
            text_menu = _("Please choose a category by number:\n%s") % "\n".join(lines)
            self._send_text(conversation.phone_number, text_menu)
        else:
            self._send_buttons(
                conversation.phone_number,
                _("Please choose a category:"),
                buttons,
            )

    @api.model
    def _send_products_for_category(self, conversation, category):
        templates = self.env["product.template"].search(
            [
                ("available_in_pos", "=", True),
                ("sale_ok", "=", True),
                ("active", "=", True),
                ("pos_categ_ids", "in", [category.id]),
            ],
            limit=10,
        )
        products = templates.mapped("product_variant_id")
        if not products:
            self._send_text(
                conversation.phone_number,
                _("No products found in this category. Please choose another category."),
            )
            self._send_category_menu(conversation)
            return

        provider = self._get_provider()
        menu_map = {}
        buttons = []
        for index, product in enumerate(products, start=1):
            menu_map[str(index)] = product.id
            buttons.append({"id": f"prod_{product.id}", "title": product.display_name[:20]})
        conversation.state = "awaiting_product"
        conversation.set_menu_map(menu_map, kind="product")

        if provider == "twilio":
            lines = []
            for index, product in enumerate(products, start=1):
                lines.append(f"{index}) {product.display_name}")
            text_menu = _("Category: %s\nChoose a product by number:\n%s") % (
                category.display_name or category.name,
                "\n".join(lines),
            )
            self._send_text(conversation.phone_number, text_menu[:1500])
        else:
            self._send_buttons(
                conversation.phone_number,
                _("Please choose a product:"),
                buttons,
            )

    @api.model
    def _send_quantity_prompt(self, conversation, product):
        self._send_buttons(
            conversation.phone_number,
            _("Select quantity for %s") % product.display_name,
            [
                {"id": "qty_1", "title": "1"},
                {"id": "qty_2", "title": "2"},
                {"id": "qty_other", "title": _("Other")},
            ],
        )

    @api.model
    def _send_next_action_buttons(self, conversation):
        cart = conversation.get_cart_lines()
        lines_text = "\n".join([f"- {line['name']} x {line['qty']}" for line in cart])
        message = _("Cart updated:\n%s\n\nChoose next action:") % lines_text
        if self._get_provider() == "twilio":
            twilio_message = (
                f"{message}\n"
                f"1) {_('Add More')}\n"
                f"2) {_('Submit')}\n"
                f"3) {_('Cancel')}"
            )
            self._send_text(conversation.phone_number, twilio_message[:1500])
            return
        self._send_buttons(
            conversation.phone_number,
            message[:1024],
            [
                {"id": "add_more", "title": _("Add More")},
                {"id": "submit_order", "title": _("Submit")},
                {"id": "cancel_order", "title": _("Cancel")},
            ],
        )

    @api.model
    def _send_text(self, phone_number, body):
        provider = self._get_provider()
        if provider == "twilio":
            self._send_twilio_text(phone_number, body)
            return
        self._send_meta_message(
            {
                "messaging_product": "whatsapp",
                "to": phone_number,
                "type": "text",
                "text": {"body": body},
            }
        )

    @api.model
    def _send_buttons(self, phone_number, body, buttons):
        provider = self._get_provider()
        if provider == "twilio":
            instruction = body
            for button in buttons[:3]:
                instruction += f"\n- {button['title']}: {button['id']}"
            self._send_twilio_text(phone_number, instruction)
            return
        payload_buttons = []
        for item in buttons[:3]:
            payload_buttons.append(
                {"type": "reply", "reply": {"id": item["id"], "title": item["title"][:20]}}
            )
        payload = {
            "messaging_product": "whatsapp",
            "to": phone_number,
            "type": "interactive",
            "interactive": {
                "type": "button",
                "body": {"text": body[:1024]},
                "action": {"buttons": payload_buttons},
            },
        }
        self._send_meta_message(payload)

    @api.model
    def _send_list(self, phone_number, body, button_label, rows):
        """Meta interactive list: up to 10 rows, 24-char titles, 72-char descriptions."""
        payload_rows = []
        for row in rows[:10]:
            item = {"id": row["id"], "title": row["title"][:24]}
            if row.get("description"):
                item["description"] = row["description"][:72]
            payload_rows.append(item)
        self._send_meta_message(
            {
                "messaging_product": "whatsapp",
                "to": phone_number,
                "type": "interactive",
                "interactive": {
                    "type": "list",
                    "body": {"text": body[:1024]},
                    "action": {
                        "button": button_label[:20],
                        "sections": [{"title": button_label[:24], "rows": payload_rows}],
                    },
                },
            }
        )

    @api.model
    def _send_meta_message(self, payload):
        phone_number_id = self._get_param("custom_whatsapp_pos_connector.meta_phone_number_id")
        access_token = self._get_param("custom_whatsapp_pos_connector.meta_access_token")
        if not phone_number_id or not access_token:
            _logger.warning("WhatsApp Meta settings are incomplete, outgoing message skipped.")
            self._log_debug("meta.send", "warning", "Meta settings incomplete", payload)
            return False
        url = f"https://graph.facebook.com/v22.0/{phone_number_id}/messages"
        headers = {"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"}
        try:
            response = requests.post(url, headers=headers, json=payload, timeout=20)
            if response.status_code >= 400:
                _logger.warning("Meta message send failed: %s", response.text)
                self._log_debug(
                    "meta.send",
                    "error",
                    f"Meta send failed ({response.status_code})",
                    {"payload": payload, "response": response.text},
                )
                return False
            self._log_debug("meta.send", "info", "Meta send success", payload)
            return True
        except Exception as error:
            _logger.exception("Meta message send exception: %s", error)
            self._log_debug("meta.send", "error", f"Meta send exception: {error}", payload)
            return False

    @api.model
    def _send_twilio_text(self, phone_number, body):
        account_sid = self._get_param("custom_whatsapp_pos_connector.twilio_account_sid")
        auth_token = self._get_param("custom_whatsapp_pos_connector.twilio_auth_token")
        sender = self._get_param("custom_whatsapp_pos_connector.twilio_whatsapp_from")
        if not account_sid or not auth_token or not sender:
            _logger.warning("Twilio settings are incomplete, outgoing message skipped.")
            self._log_debug(
                "twilio.send",
                "warning",
                "Twilio settings incomplete",
                {
                    "has_account_sid": bool(account_sid),
                    "has_auth_token": bool(auth_token),
                    "sender": sender,
                },
            )
            return False
        if not str(sender).strip().startswith("whatsapp:"):
            sender = f"whatsapp:{str(sender).strip()}"

        to_phone = self._ensure_twilio_whatsapp_to(phone_number)
        if not to_phone:
            self._log_debug("twilio.send", "warning", "Twilio To phone invalid", phone_number)
            return False

        url = f"https://api.twilio.com/2010-04-01/Accounts/{account_sid}/Messages.json"
        data = {"From": sender, "To": to_phone, "Body": body}
        try:
            response = requests.post(url, data=data, auth=(account_sid, auth_token), timeout=20)
            if response.status_code >= 400:
                _logger.warning("Twilio message send failed: %s", response.text)
                self._log_debug(
                    "twilio.send",
                    "error",
                    f"Twilio send failed ({response.status_code})",
                    {"payload": data, "response": response.text},
                )
                return False
            self._log_debug("twilio.send", "info", "Twilio send success", data)
            return True
        except Exception as error:
            _logger.exception("Twilio message send exception: %s", error)
            self._log_debug("twilio.send", "error", f"Twilio send exception: {error}", data)
            return False

    @api.model
    def _extract_text_message(self, message):
        if message.get("type") == "text":
            return (message.get("text") or {}).get("body") or ""
        return ""

    @api.model
    def _extract_action_id(self, message):
        if message.get("type") == "interactive":
            interactive = message.get("interactive", {})
            if interactive.get("type") == "button_reply":
                return (interactive.get("button_reply") or {}).get("id")
            if interactive.get("type") == "list_reply":
                return (interactive.get("list_reply") or {}).get("id")
        if message.get("type") == "button":
            return (message.get("button") or {}).get("payload")
        return False

    @api.model
    def _extract_location(self, message):
        if message.get("type") != "location":
            return False
        location = message.get("location") or {}
        try:
            return float(location["latitude"]), float(location["longitude"])
        except (KeyError, TypeError, ValueError):
            return False

    @api.model
    def _get_param(self, key):
        return self.env["ir.config_parameter"].sudo().get_param(key)

    @api.model
    def _get_provider(self):
        return self._get_param("custom_whatsapp_pos_connector.provider") or "meta"

    @api.model
    def _is_webhook_enabled(self):
        return self._get_param("custom_whatsapp_pos_connector.webhook_enabled") != "False"

    @api.model
    def _normalize_twilio_phone(self, from_value):
        if not from_value:
            return ""
        value = from_value.strip()
        if value.startswith("whatsapp:"):
            value = value.split("whatsapp:", 1)[1]
        return value

    @api.model
    def _ensure_twilio_whatsapp_to(self, phone_number):
        if not phone_number:
            return False
        normalized = str(phone_number).strip()
        if normalized.startswith("whatsapp:"):
            return normalized
        return f"whatsapp:{normalized}"

    @api.model
    def _log_debug(self, source, level, message, payload=None):
        try:
            if isinstance(payload, (dict, list)):
                payload_text = json.dumps(payload, ensure_ascii=False)
            elif payload is None:
                payload_text = False
            else:
                payload_text = str(payload)
            self.env["whatsapp.pos.debug.log"].sudo().create(
                {
                    "source": source,
                    "level": level,
                    "message": message[:255],
                    "payload": payload_text,
                }
            )
        except Exception:
            # Never break business flow because of debug logger.
            pass

    @api.model
    def action_send_test_menu(self, phone_number):
        if not phone_number:
            raise UserError(_("Phone number is required."))
        conv = self._get_or_create_conversation(phone_number)
        self._send_category_menu(conv)
        return True


class WhatsappPosOrderLine(models.Model):
    _name = "whatsapp.pos.order.line"
    _description = "WhatsApp POS Order Line"

    order_id = fields.Many2one("whatsapp.pos.order", required=True, ondelete="cascade")
    product_id = fields.Many2one("product.product", required=True, ondelete="restrict")
    qty = fields.Float(default=1.0, required=True)
    price_unit = fields.Float(required=True)
    subtotal = fields.Float(compute="_compute_subtotal", store=True)

    @api.depends("qty", "price_unit")
    def _compute_subtotal(self):
        for rec in self:
            rec.subtotal = (rec.qty or 0.0) * (rec.price_unit or 0.0)

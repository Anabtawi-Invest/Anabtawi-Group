# Anabtawi WhatsApp Orders (Odoo 19)

Status: scaffold, not yet tested against a running Odoo 19 instance.

## What is built
- `anabtawi.branch`: branch master data (warehouse, coordinates, delivery radius, hours, WhatsApp number IDs).
- `find_branches_for_order()`: nearest-first branch selection by distance, opening hours (Amman time), and stock for each line.
- `sale.order` extensions: WhatsApp reference, branch, status, timestamps, and computed preparation and total minutes.
- `anabtawi.order.status.log`: one row per status change, with source and actor.
- Webhook at `/anabtawi/whatsapp/webhook`: verification handshake, signature check, duplicate protection, and branch button handling (`status|<status>|<order id>`).
- `anabtawi.wa.client`: sends text and approved template messages through the Cloud API.

## Not built yet (waiting on decisions)
- Customer ordering conversation (location pin, branch choice, cart). The webhook has a TODO for it.
- Order creation from a completed conversation.
- Payment (cash on delivery assumed for now).
- Message templates. Names are placeholders: `anabtawi_order_confirmation`, `anabtawi_order_accepted`, `anabtawi_order_ready`, `anabtawi_order_out`, `anabtawi_order_delivered`. They must be created and approved in Meta.
- Branch order-alert message and its buttons. The button id format is defined; the sending code is not written yet.

## Configuration
Set these in Odoo under Settings → WhatsApp Orders (administrators only). The values are stored as system parameters, which the webhook and sender read:
- `anabtawi.wa_verify_token`: any random string; the same value goes into Meta's webhook setup.
- `anabtawi.wa_app_secret`: the Meta app secret, used to verify webhook signatures.
- `anabtawi.wa_access_token`: a permanent system-user token.
- `anabtawi.wa_graph_version`: default `v21.0`; check Meta's current version before going live.

The secret and token fields are masked in the form.

## Test plan
1. Install on a staging copy of the database with one test branch.
2. Verify the webhook with Meta's test tool; confirm an unsigned POST is rejected.
3. Call `find_branches_for_order` with a known coordinate and check the nearest open branch.
4. Create a test order, then advance it through each status by calling `action_wa_advance_status`; confirm the timestamps and durations.
5. Send one template message to a test number per status.
6. Only then enable it on a live branch.

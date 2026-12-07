# -*- coding: utf-8 -*-
"""Remove the Compliance Documents demo data created by compliance_demo_data.py.

Run from the Odoo.sh shell (staging only):
    odoo-bin shell < ~/src/user/anabtawi_compliance_documents/docs/compliance_demo_cleanup.py

Only records marked as demo are removed: documents named [DEMO] ..., employee profile
lines with the demo file location, their Documents app copies (matched by the exact
file content), and the demo import pack. Company settings are left as they are.
"""
DEMO = "[DEMO]"
DEMO_LOCATION = "[DEMO] Cabinet A"
DEMO_ATTACHMENT_PREFIX = "compliance_demo_"

if "-main-" in env.cr.dbname:
    raise SystemExit("This is the production database. Demo cleanup is for staging only.")

Doc = env["compliance.document"].with_context(active_test=False)
Attachment = env["ir.attachment"]
has_lines = "hr.health.employee.document" in env and "employee_id" in Doc._fields

docs = Doc.search([("name", "=like", f"{DEMO}%")])
lines = env["hr.health.employee.document"]
if has_lines:
    lines = env["hr.health.employee.document"].search([("file_location", "=", DEMO_LOCATION)])
    lines |= docs.employee_document_id.filtered(lambda l: l.file_location == DEMO_LOCATION)
    docs |= Doc.search([("employee_document_id", "in", lines.ids)])

checksums = set(Attachment.search([
    "|",
    "&", ("res_model", "=", "compliance.document"), ("res_id", "in", docs.ids),
    "&", ("res_model", "=", "hr.health.employee.document"), ("res_id", "in", lines.ids),
]).mapped("checksum"))
documents_files = env["documents.document"].with_context(active_test=False).search([
    ("type", "=", "binary"),
    ("attachment_id.checksum", "in", list(checksums)),
]) if checksums else env["documents.document"]
documents_files |= docs.documents_document_id

print(f"Demo compliance documents: {len(docs)}")
print(f"Demo employee profile lines: {len(lines)}")
print(f"Demo files in the Documents app: {len(documents_files)}")

documents_files.unlink()
lines.unlink()
docs.unlink()
packs = Attachment.search([("name", "=like", f"{DEMO_ATTACHMENT_PREFIX}%"), ("res_model", "=", False)])
packs.unlink()
env.cr.commit()
print(f"DONE removed documents={len(docs)} lines={len(lines)} files={len(documents_files)} packs={len(packs)}")

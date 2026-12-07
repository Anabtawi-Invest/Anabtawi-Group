# -*- coding: utf-8 -*-
"""Compliance Documents demo data, for STAGING only.

Run from the Odoo.sh shell:
    odoo-bin shell < ~/src/user/anabtawi_compliance_documents/docs/compliance_demo_data.py

Creates [DEMO] company documents in every status, employee documents linked to the
employee profile (when the Employee Documents module is installed), runs the daily
reminder job, and saves an import test pack (Excel + ZIP) as downloadable files.
Remove everything with compliance_demo_cleanup.py.
"""
import base64
import io
import zipfile
from datetime import timedelta

import openpyxl
from openpyxl.styles import Font

from odoo import fields

DEMO = "[DEMO]"
DEMO_LOCATION = "[DEMO] Cabinet A"
DEMO_ATTACHMENT_PREFIX = "compliance_demo_"

if "-main-" in env.cr.dbname:
    raise SystemExit("This is the production database. Demo data is for staging only.")

Doc = env["compliance.document"]
Employee = env["hr.employee"]
today = fields.Date.today()
has_employee_docs = "employee_id" in Doc._fields


def pdf_bytes(title, *lines):
    """A small one-page PDF so every demo document has a real file to preview."""
    def esc(text):
        return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    rows = [f"BT /F1 20 Tf 60 770 Td ({esc(title)}) Tj ET"]
    y = 730
    for line in ("DEMO DOCUMENT - for testing only",) + lines:
        rows.append(f"BT /F1 12 Tf 60 {y} Td ({esc(line)}) Tj ET")
        y -= 22
    stream = "\n".join(rows).encode("latin-1", "replace")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
    ]
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(b"%d 0 obj\n" % number + body + b"\nendobj\n")
    xref = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1))
    for offset in offsets:
        out.write(b"%010d 00000 n \n" % offset)
    out.write(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref))
    return out.getvalue()


def employee_key(employee):
    """Badge / employee number when available, so the import matches exactly one person."""
    for field_name in ("barcode", "registration_number", "employee_number"):
        if field_name in employee._fields and employee[field_name]:
            return employee[field_name]
    return employee.name


# ----------------------------------------------------------------------
# People and settings
# ----------------------------------------------------------------------

staff = Employee.search([
    ("user_id", "!=", False),
    ("user_id.share", "=", False),
    ("department_id", "!=", False),
    ("company_id", "!=", False),
], order="id")
with_manager = staff.filtered(lambda e: e.department_id.manager_id.user_id)
responsible = (with_manager or staff)[:1]
if not responsible:
    raise SystemExit("Need at least one employee with an Odoo user and a department.")
company = responsible.company_id
department = responsible.department_id
backup = staff.filtered(lambda e: e.company_id == company and e != responsible)[:1]
admin = env.ref("base.user_admin")

settings = {}
if not company.compliance_manager_user_id:
    settings["compliance_manager_user_id"] = admin.id
if not company.compliance_gm_user_id:
    settings["compliance_gm_user_id"] = admin.id
if "compliance_hr_responsible_id" in company._fields and not company.compliance_hr_responsible_id:
    settings["compliance_hr_responsible_id"] = responsible.id
if settings:
    company.write(settings)

print(f"Company: {company.name}")
print(f"Responsible: {responsible.name} ({responsible.user_id.login}), department {department.display_name}")
print(f"Department manager: {department.manager_id.name or '-'} ({department.manager_id.user_id.login or 'no user'})")
print(f"Backup: {backup.name or '-'}")
print(f"GM: {company.compliance_gm_user_id.login}  Compliance Manager: {company.compliance_manager_user_id.login}")


def ctype(xmlid):
    return env.ref(f"anabtawi_compliance_documents.type_{xmlid}")


def demo_doc(name, type_xmlid, reference, days, authority, **extra):
    expiry = today + timedelta(days=days) if days is not None else False
    vals = {
        "name": f"{DEMO} {name}",
        "type_id": ctype(type_xmlid).id,
        "reference": reference,
        "company_id": company.id,
        "issuing_authority": authority,
        "issue_date": expiry - timedelta(days=365) if expiry else today - timedelta(days=200),
        "expiry_date": expiry,
        "department_id": department.id,
        "responsible_id": responsible.id,
        "backup_id": backup.id or False,
        "document_file": base64.b64encode(pdf_bytes(name, f"Number: {reference}", f"Issued by: {authority}")),
        "document_filename": f"{reference}.pdf",
        "notes": "<p>Demo record for testing reminders and escalation.</p>",
    }
    vals.update(extra)
    return Doc.create(vals)


# ----------------------------------------------------------------------
# Company documents: one per status and reminder step
# ----------------------------------------------------------------------

created = Doc
created |= demo_doc("Factory Licence - Main Plant", "factory_licence", "DEMO-FAC-001", 200,
                    "Ministry of Industry, Trade and Supply")
created |= demo_doc("Import Licence - Cheese from Egypt", "import_export", "DEMO-IMP-001", 85,
                    "Ministry of Industry, Trade and Supply")
created |= demo_doc("Certificate of Origin - Batch 12", "certificate_origin", "DEMO-COO-012", 55,
                    "Amman Chamber of Industry")
created |= demo_doc("Food Safety Certificate", "health_quality", "DEMO-JFDA-07", 28,
                    "Jordan Food and Drug Administration")
created |= demo_doc("Warehouse Permit", "government_permit", "DEMO-GAM-33", 12,
                    "Greater Amman Municipality")
created |= demo_doc("Fire Insurance Policy", "insurance_policy", "DEMO-INS-900", 5,
                    "Jordan Insurance Company")
created |= demo_doc("Vocational Licence - Irbid Branch", "professional_licence", "DEMO-VOC-21", -10,
                    "Irbid Municipality")
created |= demo_doc("Lease Contract - Head Office", "contract", "DEMO-CON-01", None, "Landlord")

renewal = demo_doc("Supply Agreement - Packaging", "contract", "DEMO-CON-05", 20, "Packaging supplier")
renewal.action_start_renewal()
created |= renewal

old_version = demo_doc("Import Licence - Dairy", "import_export", "DEMO-IMP-000", -40,
                       "Ministry of Industry, Trade and Supply")
new_version = demo_doc("Import Licence - Dairy", "import_export", "DEMO-IMP-000-R", 325,
                       "Ministry of Industry, Trade and Supply", previous_id=old_version.id)
created |= old_version | new_version

vehicle = env["fleet.vehicle"].search([("company_id", "in", [company.id, False])], limit=1)
if vehicle:
    created |= demo_doc(f"Vehicle Licence - {vehicle.license_plate or vehicle.name}", "vehicle_licence",
                        "DEMO-VEH-01", 25, "Drivers and Vehicles Licensing Department",
                        vehicle_id=vehicle.id)

# ----------------------------------------------------------------------
# Employee documents (Employee Documents module)
# ----------------------------------------------------------------------

employee_lines = env["hr.health.employee.document"] if has_employee_docs else None
free_employee = None
if has_employee_docs:
    Line = env["hr.health.employee.document"]
    used = []

    def pick_employee(hr_type):
        """An active employee of the company with no line of this type yet, so real data is untouched."""
        taken = Line.search([("document_type_id", "=", hr_type.id)]).employee_id.ids
        employee = Employee.search(
            [("company_id", "=", company.id), ("id", "not in", taken + used)], limit=1
        )
        if employee:
            used.append(employee.id)
        return employee

    def hr_type(code):
        return env.ref(f"hr_enhancement.hr_ae_doc_type_{code}")

    # Added from Compliance: the line appears on the employee profile.
    for code, days in (("passport", 20), ("work_permit", -5)):
        employee = pick_employee(hr_type(code))
        if not employee:
            continue
        compliance_type = hr_type(code)._get_compliance_type()
        doc = Doc.create({
            "name": f"{DEMO} {compliance_type.name} - {employee.name}",
            "type_id": compliance_type.id,
            "employee_id": employee.id,
            "expiry_date": today + timedelta(days=days),
            "file_location": DEMO_LOCATION,
            "document_file": base64.b64encode(pdf_bytes(compliance_type.name, employee.name)),
            "document_filename": f"{code}_{employee.id}.pdf",
        })
        created |= doc

    # Added on the employee profile: the Compliance record is created automatically.
    for code, days in (("health_certificate", 100), ("family_book", None)):
        employee = pick_employee(hr_type(code))
        if not employee:
            continue
        line = Line.create({
            "employee_id": employee.id,
            "document_type_id": hr_type(code).id,
            "expiry_date": today + timedelta(days=days) if days is not None else False,
            "file_location": DEMO_LOCATION,
            "document_file": base64.b64encode(pdf_bytes(hr_type(code).name, employee.name)),
            "document_filename": f"{code}_{employee.id}.pdf",
        })
        doc = line.compliance_document_id
        if doc:
            doc.write({"name": f"{DEMO} {doc.name}"})
            created |= doc
        employee_lines |= line

    free_employee = pick_employee(hr_type("driving_license"))

# ----------------------------------------------------------------------
# Daily job: reminders, escalations, expiry alerts and the dashboard log
# ----------------------------------------------------------------------

Doc._cron_process_expiries()
env.cr.commit()

print("\nDemo documents by status:")
for state, count in Doc._read_group([("id", "in", created.ids)], ["state"], ["__count"]):
    print(f"  {state}: {count}")
logs = env["compliance.notification.log"].search([("document_id", "in", created.ids)])
for kind in ("reminder", "escalation", "expired"):
    print(f"  {kind} notifications logged: {len(logs.filtered(lambda l: l.kind == kind))}")
if employee_lines:
    print(f"  employee profile lines created from the profile side: {len(employee_lines)}")

# ----------------------------------------------------------------------
# Import test pack: Excel + ZIP, with good rows, one update and error rows
# ----------------------------------------------------------------------

def type_name(type_xmlid):
    return ctype(type_xmlid).with_context(lang="en_US").name


def ddmmyyyy(days):
    return (today + timedelta(days=days)).strftime("%d/%m/%Y")


header = [
    "Document Name", "Document Type *", "Document Number", "Company", "Employee",
    "Issuing Authority", "Issue Date", "Expiry Date", "Responsible Department",
    "Responsible Employee", "Backup Employee", "File Location", "Notes", "File Name",
]
resp_key = employee_key(responsible)
dept_name = department.complete_name or department.name
rows = [
    # 1. New company document with a file.
    [f"{DEMO} ISO 22000 Certificate", type_name("health_quality"), "DEMO-ISO-22", company.name, "",
     "ISO certification body", "01/01/2026", ddmmyyyy(150), dept_name, resp_key, "", "", "Expected: New",
     "ISO_22000.pdf"],
    # 2. Update: same type, number and company as an existing demo document; new expiry and file.
    ["", type_name("import_export"), "DEMO-IMP-001", company.name, "", "", "", ddmmyyyy(400), "", "", "",
     "", "Expected: Update", "DEMO-IMP-001-renewed.pdf"],
    # 3. Unknown document type.
    [f"{DEMO} Bad type", "Magic Licence", "DEMO-ERR-1", company.name, "", "", "", ddmmyyyy(60), dept_name,
     resp_key, "", "", "Expected: Error - type not found", ""],
    # 4. File listed but missing from the ZIP.
    [f"{DEMO} Missing file", type_name("other"), "DEMO-ERR-2", company.name, "", "", "", ddmmyyyy(60),
     dept_name, resp_key, "", "", "Expected: Error - file not in ZIP", "missing_file.pdf"],
    # 5. Invalid date.
    [f"{DEMO} Bad date", type_name("other"), "DEMO-ERR-3", company.name, "", "", "", "31/02/2027",
     dept_name, resp_key, "", "", "Expected: Error - invalid date", ""],
    # 6. New company document without expiry or file.
    [f"{DEMO} Bank Guarantee Letter", type_name("other"), "DEMO-BG-1", company.name, "", "Bank", "", "",
     dept_name, resp_key, "", "", "Expected: New, No Expiry", ""],
]
zip_files = {
    "ISO_22000.pdf": pdf_bytes("ISO 22000 Certificate", "Number: DEMO-ISO-22"),
    "DEMO-IMP-001-renewed.pdf": pdf_bytes("Import Licence - renewed", "Number: DEMO-IMP-001"),
}
if has_employee_docs:
    passport_type = env.ref("hr_enhancement.hr_ae_doc_type_passport")._get_compliance_type()
    # 7. Employee document type without an employee.
    rows.append(["", passport_type.with_context(lang="en_US").name, "", company.name, "", "", "",
                 ddmmyyyy(300), "", "", "", "", "Expected: Error - employee required", ""])
    if free_employee:
        driving_type = env.ref("hr_enhancement.hr_ae_doc_type_driving_license")._get_compliance_type()
        # 8. New employee document with an Arabic file name; it also appears on the profile.
        rows.append(["", driving_type.with_context(lang="en_US").name, "", company.name,
                     employee_key(free_employee), "", "", ddmmyyyy(45), "", "", "", DEMO_LOCATION,
                     "Expected: New employee document", "رخصة قيادة.pdf"])
        zip_files["رخصة قيادة.pdf"] = pdf_bytes("Driving licence", free_employee.name)

workbook = openpyxl.Workbook()
sheet = workbook.active
sheet.title = "Documents"
sheet.append(header)
for cell in sheet[1]:
    cell.font = Font(bold=True)
for row in rows:
    sheet.append(row)
excel_buffer = io.BytesIO()
workbook.save(excel_buffer)

zip_buffer = io.BytesIO()
with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as archive:
    for name, content in zip_files.items():
        archive.writestr(name, content)

Attachment = env["ir.attachment"]
Attachment.search([("name", "=like", f"{DEMO_ATTACHMENT_PREFIX}%"), ("res_model", "=", False)]).unlink()
excel_att = Attachment.create({
    "name": f"{DEMO_ATTACHMENT_PREFIX}import.xlsx",
    "datas": base64.b64encode(excel_buffer.getvalue()),
    "mimetype": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
})
zip_att = Attachment.create({
    "name": f"{DEMO_ATTACHMENT_PREFIX}files.zip",
    "datas": base64.b64encode(zip_buffer.getvalue()),
    "mimetype": "application/zip",
})
env.cr.commit()

base_url = env["ir.config_parameter"].get_param("web.base.url")
print("\nImport test pack (open while logged in as admin):")
print(f"  Excel: {base_url}/web/content/{excel_att.id}?download=true")
print(f"  ZIP:   {base_url}/web/content/{zip_att.id}?download=true")
print(f"\nDONE demo documents={len(created)}")

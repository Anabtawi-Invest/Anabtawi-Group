# -*- coding: utf-8 -*-
import base64
import io
import os
import re
import zipfile
from datetime import date, datetime

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import plaintext2html

try:
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils.datetime import from_excel
    from openpyxl.worksheet.datavalidation import DataValidation
except ImportError:
    openpyxl = None

TEMPLATE_FILENAME = "compliance_documents_template.xlsx"
TEMPLATE_MAX_ROWS = 2000
DATE_FORMATS = ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%Y/%m/%d", "%d.%m.%Y")
EMPLOYEE_NUMBER_FIELDS = ("barcode", "registration_number", "employee_number", "sb_employee_number")

# (key, English header, Arabic header, column width, required field on the document)
COLUMNS = [
    ("name", "Document Name", "اسم الوثيقة", 34, None),
    ("type", "Document Type", "نوع الوثيقة", 34, None),
    ("reference", "Document Number", "رقم الوثيقة", 20, None),
    ("company", "Company", "الشركة", 26, None),
    ("employee", "Employee", "الموظف", 30, "employee_id"),
    ("issuing_authority", "Issuing Authority", "جهة الإصدار", 26, None),
    ("issue_date", "Issue Date", "تاريخ الإصدار", 14, None),
    ("expiry_date", "Expiry Date", "تاريخ الانتهاء", 14, None),
    ("department", "Responsible Department", "القسم المسؤول", 26, None),
    ("responsible", "Responsible Employee", "الموظف المسؤول", 30, None),
    ("backup", "Backup Employee", "الموظف البديل", 30, None),
    ("file_location", "File Location", "موقع الملف", 22, "file_location"),
    ("notes", "Notes", "ملاحظات", 34, None),
    ("file_name", "File Name", "اسم الملف", 34, None),
]


def _normalize(value):
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return re.sub(r"\s+", " ", str(value)).strip().casefold()


def _text(value):
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, datetime):
        value = value.date()
    return str(value).strip()


class ComplianceDocumentImport(models.TransientModel):
    _name = "compliance.document.import"
    _description = "Compliance Documents Import"

    state = fields.Selection(
        [("upload", "Upload"), ("preview", "Preview"), ("done", "Done")],
        default="upload",
        required=True,
    )
    template_file = fields.Binary(readonly=True, attachment=False)
    template_name = fields.Char(default=TEMPLATE_FILENAME)
    excel_file = fields.Binary(string="Excel File", attachment=False)
    excel_filename = fields.Char()
    zip_file = fields.Binary(
        string="Files (ZIP)",
        attachment=False,
        help="A ZIP of the document files. The File Name column of each row must match "
        "a file name inside the ZIP.",
    )
    zip_filename = fields.Char()
    line_ids = fields.One2many("compliance.document.import.line", "wizard_id", string="Rows")
    create_count = fields.Integer(compute="_compute_counts")
    update_count = fields.Integer(compute="_compute_counts")
    error_count = fields.Integer(compute="_compute_counts")
    imported_count = fields.Integer(readonly=True)
    updated_count = fields.Integer(readonly=True)
    failed_count = fields.Integer(readonly=True)
    failed_file = fields.Binary(readonly=True, attachment=False)
    failed_filename = fields.Char(readonly=True)
    preview_summary = fields.Char(compute="_compute_counts")
    done_summary = fields.Char(compute="_compute_done_summary")

    @api.depends("line_ids.status")
    def _compute_counts(self):
        for wizard in self:
            statuses = wizard.line_ids.mapped("status")
            wizard.create_count = statuses.count("create")
            wizard.update_count = statuses.count("update")
            wizard.error_count = statuses.count("error")
            wizard.preview_summary = self.env._(
                "%(new)s new, %(update)s to update, %(error)s with problems. Rows with "
                "problems are skipped and returned in an Excel file after the import.",
                new=wizard.create_count,
                update=wizard.update_count,
                error=wizard.error_count,
            )

    @api.depends("imported_count", "updated_count", "failed_count")
    def _compute_done_summary(self):
        for wizard in self:
            wizard.done_summary = self.env._(
                "Import finished: %(created)s created, %(updated)s updated, %(failed)s failed.",
                created=wizard.imported_count,
                updated=wizard.updated_count,
                failed=wizard.failed_count,
            )

    @api.onchange("excel_file", "zip_file")
    def _onchange_files(self):
        self.state = "upload"
        self.line_ids = [fields.Command.clear()]

    def _reopen(self):
        return {
            "type": "ir.actions.act_window",
            "res_model": self._name,
            "res_id": self.id,
            "view_mode": "form",
            "target": "new",
            "name": self.env._("Import Documents"),
        }

    def _check_openpyxl(self):
        if not openpyxl:
            raise UserError(self.env._(
                "The Python package 'openpyxl' is required to read and write Excel files."
            ))

    def _get_columns(self):
        document_fields = self.env["compliance.document"]._fields
        return [column for column in COLUMNS if not column[4] or column[4] in document_fields]

    def _has_employee_documents(self):
        return "employee_id" in self.env["compliance.document"]._fields

    # ------------------------------------------------------------------
    # Template
    # ------------------------------------------------------------------

    def action_download_template(self):
        self.ensure_one()
        self._check_openpyxl()
        columns = self._get_columns()
        doc_types = self.env["compliance.document.type"].search([])
        companies = self.env.companies

        workbook = openpyxl.Workbook()
        sheet = workbook.active
        sheet.title = "Documents"
        header_font = Font(bold=True, color="FFFFFF")
        header_fill = PatternFill("solid", fgColor="1F4F8F")
        letters = {}
        for index, (key, label, _ar, width, _field) in enumerate(columns, start=1):
            cell = sheet.cell(row=1, column=index, value=label + (" *" if key == "type" else ""))
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = Alignment(horizontal="center", vertical="center")
            sheet.column_dimensions[cell.column_letter].width = width
            letters[key] = cell.column_letter
            if key in ("issue_date", "expiry_date"):
                for row in range(2, TEMPLATE_MAX_ROWS + 1):
                    sheet.cell(row=row, column=index).number_format = "dd/mm/yyyy"
        sheet.freeze_panes = "A2"

        lists = workbook.create_sheet("Lists")
        lists["A1"], lists["B1"] = "Document Types", "Companies"
        for index, doc_type in enumerate(doc_types, start=2):
            lists.cell(row=index, column=1, value=doc_type.name)
        for index, company in enumerate(companies, start=2):
            lists.cell(row=index, column=2, value=company.name)
        lists.sheet_state = "hidden"
        for list_column, count, key in (("A", len(doc_types), "type"), ("B", len(companies), "company")):
            if not count or key not in letters:
                continue
            validation = DataValidation(
                type="list",
                formula1=f"=Lists!${list_column}$2:${list_column}${count + 1}",
                allow_blank=True,
                showErrorMessage=True,
                errorStyle="stop",
            )
            sheet.add_data_validation(validation)
            validation.add(f"{letters[key]}2:{letters[key]}{TEMPLATE_MAX_ROWS}")

        descriptions = {
            "name": "Name of the document. Optional for employee documents (Type - Employee is used).",
            "type": "Required. Pick from the list. Employee document types need the Employee column.",
            "reference": "Licence, certificate or policy number. Used with the type and company "
            "to find an existing company document to update.",
            "company": "Company name as in Odoo. Empty = the company selected in Odoo.",
            "employee": "Only for employee documents: employee name or badge / employee number.",
            "issuing_authority": "Who issued the document, for example the ministry.",
            "issue_date": "Date format DD/MM/YYYY.",
            "expiry_date": "Date format DD/MM/YYYY. Empty = No Expiry.",
            "department": "Company documents: department name. Empty = the responsible employee's department.",
            "responsible": "Company documents: required. Employee name or badge / employee number.",
            "backup": "Optional. Employee name or badge / employee number.",
            "file_location": "Where the paper original is kept.",
            "notes": "Optional notes.",
            "file_name": "Exact name of the file inside the ZIP, for example Import_Licence.pdf.",
        }
        help_sheet = workbook.create_sheet("Instructions")
        help_sheet.column_dimensions["A"].width = 26
        help_sheet.column_dimensions["B"].width = 100
        rows = [("Column", "Description")] + [
            (label, descriptions[key]) for key, label, _ar, _w, _f in columns
        ] + [
            ("", ""),
            ("Files", "Put all files in one folder, right-click it, choose Send to > Compressed "
             "(zipped) folder, and upload the ZIP together with this sheet."),
            ("Existing documents", "Employee documents are matched by employee and type, company "
             "documents by type, number and company. Matches are updated and their file replaced."),
        ]
        for row_index, (col_a, col_b) in enumerate(rows, start=1):
            help_sheet.cell(row=row_index, column=1, value=col_a)
            help_sheet.cell(row=row_index, column=2, value=col_b)
            if row_index == 1:
                help_sheet.cell(row=1, column=1).font = Font(bold=True)
                help_sheet.cell(row=1, column=2).font = Font(bold=True)

        buffer = io.BytesIO()
        workbook.save(buffer)
        self.write({"template_file": base64.b64encode(buffer.getvalue())})
        return {
            "type": "ir.actions.act_url",
            "url": f"/web/content/{self._name}/{self.id}/template_file/{TEMPLATE_FILENAME}?download=true",
            "target": "self",
        }

    # ------------------------------------------------------------------
    # Reading the files
    # ------------------------------------------------------------------

    def _read_sheet(self):
        """Return (header, [(excel_row_number, raw_values, {key: value})])."""
        self._check_openpyxl()
        if not self.excel_file:
            raise UserError(self.env._("Please upload the Excel file."))
        try:
            workbook = openpyxl.load_workbook(
                io.BytesIO(base64.b64decode(self.excel_file)), data_only=True, read_only=True
            )
        except Exception as error:
            raise UserError(self.env._(
                "The uploaded file is not a valid Excel (.xlsx) file.\n%(error)s", error=error
            ))
        sheet = workbook.worksheets[0]
        rows = sheet.iter_rows(values_only=True)
        header = list(next(rows, None) or [])
        if not header:
            raise UserError(self.env._("The Excel file is empty."))

        labels = {}
        for key, label, label_ar, _width, _field in self._get_columns():
            labels[_normalize(label)] = key
            labels[_normalize(label_ar)] = key
        column_map = {}
        for index, title in enumerate(header):
            key = labels.get(_normalize(title).rstrip("*").strip())
            if key and key not in column_map:
                column_map[key] = index
        if "type" not in column_map:
            raise UserError(self.env._(
                "The Document Type column is missing. Please use the downloaded template."
            ))

        result = []
        for row_number, values in enumerate(rows, start=2):
            values = list(values)
            row = {
                key: values[index] if index < len(values) else None
                for key, index in column_map.items()
            }
            if all(_text(value) == "" for value in row.values()):
                continue
            result.append((row_number, values, row))
        workbook.close()
        return header, result

    @staticmethod
    def _zip_entry_name(info):
        name = info.filename
        if not info.flag_bits & 0x800:
            # Windows "Compressed (zipped) folder" stores names in the OEM code page.
            raw = name.encode("cp437")
            for encoding in ("utf-8", "cp720", "cp1256"):
                try:
                    name = raw.decode(encoding)
                    break
                except UnicodeDecodeError:
                    continue
        return os.path.basename(name.replace("\\", "/"))

    def _read_zip(self):
        """Return (ZipFile or None, {normalized file name: [ZipInfo]})."""
        if not self.zip_file:
            return None, {}
        try:
            archive = zipfile.ZipFile(io.BytesIO(base64.b64decode(self.zip_file)))
        except zipfile.BadZipFile:
            raise UserError(self.env._("The uploaded files archive is not a valid ZIP file."))
        entries = {}
        for info in archive.infolist():
            if info.is_dir() or "__MACOSX" in info.filename:
                continue
            name = self._zip_entry_name(info)
            if name:
                entries.setdefault(_normalize(name), []).append(info)
        return archive, entries

    # ------------------------------------------------------------------
    # Matching
    # ------------------------------------------------------------------

    def _build_lookups(self):
        Employee = self.env["hr.employee"]
        employees = Employee.search([("company_id", "in", self.env.companies.ids + [False])])
        by_name, by_number = {}, {}
        number_fields = [f for f in EMPLOYEE_NUMBER_FIELDS if f in Employee._fields]
        for employee in employees:
            by_name.setdefault(_normalize(employee.name), Employee)
            by_name[_normalize(employee.name)] |= employee
            for field_name in number_fields:
                number = _normalize(employee[field_name])
                if number:
                    by_number.setdefault(number, Employee)
                    by_number[number] |= employee

        types = {}
        doc_types = self.env["compliance.document.type"].search([])
        for lang, _name in self.env["res.lang"].get_installed():
            for doc_type in doc_types.with_context(lang=lang):
                types.setdefault(_normalize(doc_type.name), doc_type.with_env(self.env))

        companies = {_normalize(c.name): c for c in self.env.companies}
        departments = {}
        for department in self.env["hr.department"].search(
            [("company_id", "in", self.env.companies.ids + [False])]
        ):
            for name in {department.name, department.complete_name}:
                key = (department.company_id.id, _normalize(name))
                departments.setdefault(key, self.env["hr.department"])
                departments[key] |= department
        return {
            "employees_by_name": by_name,
            "employees_by_number": by_number,
            "types": types,
            "companies": companies,
            "departments": departments,
        }

    def _find_employee(self, value, lookups, label, errors):
        text = _text(value)
        if not text:
            return self.env["hr.employee"]
        key = _normalize(value)
        matches = lookups["employees_by_number"].get(key) or lookups["employees_by_name"].get(key)
        if not matches:
            errors.append(self.env._("%(column)s '%(value)s' not found.", column=label, value=text))
        elif len(matches) > 1:
            errors.append(self.env._(
                "More than one employee matches %(column)s '%(value)s'. Use the badge / "
                "employee number instead.",
                column=label,
                value=text,
            ))
        else:
            return matches
        return self.env["hr.employee"]

    def _parse_date(self, value, label, errors):
        if value is None or _text(value) == "":
            return False
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        if isinstance(value, (int, float)):
            return from_excel(value).date()
        text = _text(value).split(" ")[0]
        for date_format in DATE_FORMATS:
            try:
                return datetime.strptime(text, date_format).date()
            except ValueError:
                continue
        errors.append(self.env._(
            "%(column)s '%(value)s' is not a valid date (use DD/MM/YYYY).",
            column=label,
            value=text,
        ))
        return False

    def _find_existing(self, doc_type, company, employee, reference):
        Document = self.env["compliance.document"]
        domain = [("type_id", "=", doc_type.id), ("state", "!=", "renewed")]
        if employee:
            domain.append(("employee_id", "=", employee.id))
        elif reference:
            domain += [("company_id", "=", company.id), ("reference", "=ilike", reference)]
            if self._has_employee_documents():
                domain.append(("employee_id", "=", False))
        else:
            return Document
        return Document.search(domain, order="id desc", limit=1)

    def _prepare_rows(self):
        """Validate every row. Returns the header and a list of row dicts."""
        header, rows = self._read_sheet()
        if not rows:
            raise UserError(self.env._("The Excel file does not contain any rows to import."))
        archive, zip_entries = self._read_zip()
        lookups = self._build_lookups()
        labels = {key: label for key, label, *_rest in self._get_columns()}
        has_employee_docs = self._has_employee_documents()
        seen_targets = {}
        prepared = []

        for row_number, raw_values, row in rows:
            errors = []
            vals = {}

            type_text = _text(row.get("type"))
            doc_type = lookups["types"].get(_normalize(type_text)) if type_text else False
            if not type_text:
                errors.append(self.env._("Document Type is missing."))
            elif not doc_type:
                errors.append(self.env._("Document Type '%(value)s' not found.", value=type_text))

            company_text = _text(row.get("company"))
            company = self.env.company
            if company_text:
                company = lookups["companies"].get(_normalize(company_text))
                if not company:
                    errors.append(self.env._(
                        "Company '%(value)s' not found or not selected in Odoo.", value=company_text
                    ))
                    company = self.env.company

            employee = self._find_employee(row.get("employee"), lookups, labels.get("employee", ""), errors)
            responsible = self._find_employee(row.get("responsible"), lookups, labels["responsible"], errors)
            backup = self._find_employee(row.get("backup"), lookups, labels["backup"], errors)

            is_employee_type = bool(
                doc_type and has_employee_docs and doc_type.hr_document_type_id
            )
            if doc_type and employee and not is_employee_type:
                errors.append(self.env._(
                    "'%(type)s' is not an employee document type, so leave Employee empty.",
                    type=doc_type.name,
                ))
            if is_employee_type and not employee and not errors:
                errors.append(self.env._(
                    "'%(type)s' is an employee document type, so Employee is required.",
                    type=doc_type.name,
                ))

            department = self.env["hr.department"]
            department_text = _text(row.get("department"))
            if department_text:
                key = _normalize(department_text)
                department = (
                    lookups["departments"].get((company.id, key))
                    or lookups["departments"].get((False, key))
                    or self.env["hr.department"]
                )
                if not department:
                    errors.append(self.env._(
                        "Department '%(value)s' not found in %(company)s.",
                        value=department_text,
                        company=company.name,
                    ))
                elif len(department) > 1:
                    errors.append(self.env._(
                        "More than one department is named '%(value)s'. Use the full name, "
                        "for example Parent / Department.",
                        value=department_text,
                    ))
                    department = self.env["hr.department"]

            issue_date = self._parse_date(row.get("issue_date"), labels["issue_date"], errors)
            expiry_date = self._parse_date(row.get("expiry_date"), labels["expiry_date"], errors)
            if issue_date and expiry_date and issue_date > expiry_date:
                errors.append(self.env._("The issue date cannot be after the expiry date."))

            file_name = _text(row.get("file_name"))
            file_entry = None
            if file_name:
                matches = zip_entries.get(_normalize(os.path.basename(file_name)), [])
                if not self.zip_file:
                    errors.append(self.env._(
                        "File '%(file)s' is listed but no ZIP was uploaded.", file=file_name
                    ))
                elif not matches:
                    errors.append(self.env._("File '%(file)s' not found in the ZIP.", file=file_name))
                elif len(matches) > 1:
                    errors.append(self.env._(
                        "More than one file in the ZIP is named '%(file)s'.", file=file_name
                    ))
                else:
                    file_entry = matches[0]

            reference = _text(row.get("reference"))
            existing = self.env["compliance.document"]
            if doc_type and not errors:
                existing = self._find_existing(doc_type, company, employee, reference)
                target = (doc_type.id, employee.id, company.id, _normalize(reference)) if (
                    employee or reference
                ) else None
                if target and target in seen_targets:
                    errors.append(self.env._(
                        "Same document as row %(row)s.", row=seen_targets[target]
                    ))
                elif target:
                    seen_targets[target] = row_number

            if doc_type and not errors and not existing and not is_employee_type:
                if not responsible:
                    errors.append(self.env._(
                        "Responsible Employee is required for company documents."
                    ))
                elif not department and not responsible.department_id:
                    errors.append(self.env._(
                        "Responsible Department is required: the responsible employee has no department."
                    ))

            name = _text(row.get("name"))
            if not errors:
                if name:
                    vals["name"] = name
                elif not existing:
                    if employee:
                        vals["name"] = f"{doc_type.name} - {employee.name}"
                    else:
                        vals["name"] = " - ".join(filter(None, [doc_type.name, reference]))
                vals["type_id"] = doc_type.id
                if not existing:
                    vals["company_id"] = company.id
                if employee:
                    vals["employee_id"] = employee.id
                for key in ("reference", "issuing_authority", "file_location"):
                    text = _text(row.get(key))
                    if text and key in labels:
                        vals[key] = text
                if issue_date:
                    vals["issue_date"] = issue_date
                if expiry_date or not existing:
                    vals["expiry_date"] = expiry_date
                if responsible:
                    vals["responsible_id"] = responsible.id
                if backup:
                    vals["backup_id"] = backup.id
                if department:
                    vals["department_id"] = department.id
                elif responsible and not existing and not is_employee_type:
                    vals["department_id"] = responsible.department_id.id
                notes = _text(row.get("notes"))
                if notes:
                    vals["notes"] = plaintext2html(notes)

            prepared.append({
                "row_number": row_number,
                "raw_values": raw_values,
                "errors": errors,
                "vals": vals,
                "existing": existing,
                "file_entry": file_entry,
                "file_name": file_entry and self._zip_entry_name(file_entry) or file_name,
                "archive": archive,
                "display": {
                    "name": name or vals.get("name") or existing.name or "",
                    "type_name": doc_type.name if doc_type else type_text,
                    "holder": employee.name if employee else company.name,
                    "expiry_date": expiry_date or False,
                },
            })
        return header, prepared

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------

    def action_check(self):
        self.ensure_one()
        _header, rows = self._prepare_rows()
        self.line_ids.unlink()
        lines = []
        for row in rows:
            if row["errors"]:
                status = "error"
            elif row["existing"]:
                status = "update"
            else:
                status = "create"
            lines.append(fields.Command.create({
                "row_number": row["row_number"],
                "status": status,
                "name": row["display"]["name"],
                "type_name": row["display"]["type_name"],
                "holder": row["display"]["holder"],
                "expiry_date": row["display"]["expiry_date"],
                "file_name": row["file_name"],
                "message": "\n".join(row["errors"]),
            }))
        self.write({"state": "preview", "line_ids": lines})
        return self._reopen()

    def action_back(self):
        self.line_ids.unlink()
        self.state = "upload"
        return self._reopen()

    def action_import(self):
        self.ensure_one()
        header, rows = self._prepare_rows()
        Document = self.env["compliance.document"]
        created = updated = 0
        failed = []
        for row in rows:
            if row["errors"]:
                failed.append((row, "\n".join(row["errors"])))
                continue
            vals = dict(row["vals"])
            if row["file_entry"]:
                vals["document_file"] = base64.b64encode(row["archive"].read(row["file_entry"]))
                vals["document_filename"] = row["file_name"]
            try:
                with self.env.cr.savepoint():
                    if row["existing"]:
                        row["existing"].write(vals)
                        updated += 1
                    else:
                        Document.create(vals)
                        created += 1
            except Exception as error:
                failed.append((row, str(error)))
        result = {
            "state": "done",
            "imported_count": created,
            "updated_count": updated,
            "failed_count": len(failed),
            "failed_file": False,
            "failed_filename": False,
        }
        if failed:
            result["failed_file"] = self._build_failed_file(header, failed)
            result["failed_filename"] = "compliance_import_failed_rows.xlsx"
        self.write(result)
        return self._reopen()

    def _build_failed_file(self, header, failed):
        workbook = openpyxl.Workbook()
        sheet = workbook.active
        sheet.title = "Failed Rows"
        sheet.append(["Row"] + [_text(h) for h in header] + ["Error"])
        for cell in sheet[1]:
            cell.font = Font(bold=True)
        for row, message in failed:
            sheet.append([row["row_number"]] + list(row["raw_values"]) + [message])
        buffer = io.BytesIO()
        workbook.save(buffer)
        return base64.b64encode(buffer.getvalue())


class ComplianceDocumentImportLine(models.TransientModel):
    _name = "compliance.document.import.line"
    _description = "Compliance Documents Import Preview Line"
    _order = "row_number"

    wizard_id = fields.Many2one("compliance.document.import", required=True, ondelete="cascade")
    row_number = fields.Integer(string="Row")
    status = fields.Selection(
        [("create", "New"), ("update", "Update"), ("error", "Error")],
        required=True,
    )
    name = fields.Char(string="Document")
    type_name = fields.Char(string="Document Type")
    holder = fields.Char(string="Employee / Company")
    expiry_date = fields.Date(string="Expiry Date")
    file_name = fields.Char(string="File")
    message = fields.Text(string="Problems")

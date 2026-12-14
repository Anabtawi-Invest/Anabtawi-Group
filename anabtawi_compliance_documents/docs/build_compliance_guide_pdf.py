# -*- coding: utf-8 -*-
"""Build the Compliance Documents user guide (EN + AR).

Requires: fpdf2 >= 2.7 and uharfbuzz (Arabic shaping and right-to-left wrapping).
"""
import re
from pathlib import Path

from fpdf import FPDF
from fpdf.fonts import FontFace

OUT_DIR = Path(__file__).resolve().parent
FONT = r"C:\Windows\Fonts\arial.ttf"
FONT_BOLD = r"C:\Windows\Fonts\arialbd.ttf"

BLUE = (20, 70, 120)
TEXT = (35, 35, 35)
MUTED = (110, 110, 110)


class GuidePDF(FPDF):
    def __init__(self, lang, header_text):
        super().__init__(format="A4")
        self.lang = lang
        self.rtl = lang == "ar"
        self.header_text = header_text
        self.align = "R" if self.rtl else "L"
        self.set_auto_page_break(auto=True, margin=18)
        self.add_font("Body", "", FONT)
        self.add_font("Body", "B", FONT_BOLD)
        self.set_margins(18, 18, 18)
        if self.rtl:
            self.set_text_shaping(
                use_shaping_engine=True, direction="rtl", script="arab", language="ara"
            )
        else:
            self.set_text_shaping(use_shaping_engine=True)

    def header(self):
        self.set_font("Body", "B", 9)
        self.set_text_color(*MUTED)
        self.cell(0, 6, self.header_text, align=self.align)
        self.ln(4)
        self.set_draw_color(200, 200, 200)
        self.line(18, self.get_y(), 192, self.get_y())
        self.ln(6)

    def footer(self):
        self.set_y(-14)
        self.set_font("Body", "", 8)
        self.set_text_color(*MUTED)
        self.cell(0, 8, str(self.page_no()), align="C")

    def title_main(self, text):
        self.set_text_color(25, 25, 25)
        self.set_font("Body", "B", 17)
        self.multi_cell(0, 9, text, align=self.align)
        self.ln(2)

    def subtitle(self, text):
        self.set_text_color(70, 70, 70)
        self.set_font("Body", "", 11)
        self.multi_cell(0, 6, text, align=self.align)
        self.ln(3)

    def section(self, text):
        if self.get_y() > 245:
            self.add_page()
        self.ln(3)
        self.set_text_color(*BLUE)
        self.set_font("Body", "B", 13)
        self.multi_cell(0, 7.5, text, align=self.align)
        self.ln(1)

    def p(self, text):
        self.set_x(self.l_margin)
        self.set_text_color(*TEXT)
        self.set_font("Body", "", 10.5)
        self.multi_cell(0, 6, text, align=self.align)
        self.ln(1.5)

    def bullet(self, text):
        self.set_x(self.l_margin)
        self.set_text_color(*TEXT)
        self.set_font("Body", "", 10.5)
        self.multi_cell(0, 6, "•  " + text, align=self.align)
        self.ln(0.6)

    def step(self, number, text):
        self.set_x(self.l_margin)
        self.set_text_color(*TEXT)
        self.set_font("Body", "", 10.5)
        self.multi_cell(0, 6, f"{number}.  {text}", align=self.align)
        self.ln(0.6)

    def box(self, title, lines):
        if self.get_y() > 230:
            self.add_page()
        self.ln(2)
        top = self.get_y()
        self.set_x(self.l_margin + 3)
        self.set_font("Body", "B", 11)
        self.set_text_color(*BLUE)
        self.multi_cell(self.epw - 6, 6.5, title, align=self.align)
        self.set_font("Body", "", 10)
        self.set_text_color(40, 40, 40)
        for line in lines:
            self.set_x(self.l_margin + 3)
            self.multi_cell(self.epw - 6, 5.8, "–  " + line, align=self.align)
        bottom = self.get_y() + 2
        self.set_draw_color(*BLUE)
        self.rect(self.l_margin, top - 2, self.epw, bottom - top + 2)
        self.set_y(bottom + 2)

    def table_rows(self, headers, rows, widths):
        if self.rtl:
            headers = list(reversed(headers))
            rows = [list(reversed(r)) for r in rows]
            widths = tuple(reversed(widths))
        self.ln(1)
        self.set_font("Body", "", 9.5)
        self.set_text_color(*TEXT)
        heading = FontFace(emphasis="BOLD", color=(255, 255, 255), fill_color=BLUE)
        with self.table(
            col_widths=widths,
            text_align=self.align,
            headings_style=heading,
            line_height=5.6,
            padding=1.6,
        ) as table:
            head = table.row()
            for h in headers:
                head.cell(h)
            for r in rows:
                row = table.row()
                for value in r:
                    row.cell(value)
        self.ln(3)


_LATIN_LABEL = re.compile(r"\(([^()]*[A-Za-z][^()]*(?:\([^()]*\)[^()]*)*)\)")


def keep_labels_together(text):
    """Use non-breaking spaces inside (English) labels.

    Otherwise an RTL line can break inside the label and the brackets end up
    on the wrong side of the English words.
    """
    return _LATIN_LABEL.sub(
        lambda m: "(" + m.group(1).replace(" ", "\u00a0") + ")", text
    )


def fix_part(part):
    if isinstance(part, str):
        return keep_labels_together(part)
    if isinstance(part, list):
        return [fix_part(p) for p in part]
    return part


def render(pdf, content):
    for item in content:
        if pdf.rtl:
            item = tuple(fix_part(part) for part in item)
        kind = item[0]
        if kind == "title":
            pdf.title_main(item[1])
        elif kind == "subtitle":
            pdf.subtitle(item[1])
        elif kind == "h":
            pdf.section(item[1])
        elif kind == "p":
            pdf.p(item[1])
        elif kind == "b":
            for text in item[1:]:
                pdf.bullet(text)
        elif kind == "steps":
            for i, text in enumerate(item[1], start=1):
                pdf.step(i, text)
        elif kind == "box":
            pdf.box(item[1], item[2])
        elif kind == "table":
            pdf.table_rows(item[1], item[2], item[3])
        elif kind == "note":
            pdf.ln(3)
            pdf.set_font("Body", "", 9)
            pdf.set_text_color(*MUTED)
            pdf.multi_cell(0, 5, item[1], align=pdf.align)


# ----------------------------------------------------------------------
# English
# ----------------------------------------------------------------------

EN = [
    ("title", "Compliance Documents — User Guide"),
    ("subtitle",
     "How Odoo keeps every licence, certificate, permit and contract in one place, "
     "reminds the responsible people before it expires, and escalates to management "
     "when the renewal has not started."),

    ("h", "1. Why this module exists"),
    ("p",
     "Expired documents were often discovered only when they were needed. For example, "
     "United's Import Certificate had expired and a cheese shipment from Egypt was held at "
     "customs for several days. This module moves the company from reacting after the "
     "problem to acting before it: every document with a validity period is registered with "
     "its expiry date and an owner, and Odoo warns the right people in time."),

    ("h", "2. What it covers"),
    ("p", "The module is installed with these document types. The administrator can add more."),
    ("b",
     "Factory / Facility Licence, and Occupational / Professional Licence",
     "Import / Export Licence or Certificate",
     "Certificate of Origin / Commercial Document",
     "Vehicle Licence and Vehicle Insurance",
     "Health / Quality / Food Safety Certificate",
     "Government / Regulatory Permit or Approval",
     "Insurance Policy, and Contract / Agreement",
     "Other Operational Document"),

    ("h", "3. Who does what (access)"),
    ("table",
     ["Role", "What they can do", "How they get it"],
     [
         ["Document Owner",
          "See and update the documents they are Responsible or Backup for. Start the renewal "
          "and register the renewed document.",
          "Automatic when chosen as Responsible or Backup employee on a document."],
         ["Department Manager",
          "Everything an owner can, plus read every document of the departments they manage.",
          "Automatic: the Manager set on the HR department."],
         ["Executive (Read Only)",
          "Read every document and the dashboard of their allowed companies.",
          "Manual. The company General Manager gets it automatically."],
         ["Compliance Manager",
          "Create, edit and delete every document of their companies. Receives every "
          "escalation and the weekly summary.",
          "Automatic when set as Compliance Manager in the Compliance settings."],
         ["Administrator",
          "Also configures document types, reminder days and escalation rules.",
          "Manual: Settings > Users > Compliance Documents."],
     ],
     (34, 82, 58)),
    ("p",
     "Users only see documents of the companies they are allowed to access. Automatic "
     "assignment only adds access and never removes it. To remove someone, the administrator "
     "edits the user's access rights."),

    ("h", "4. First-time setup (administrator)"),
    ("steps", [
        "Open Compliance > Configuration > Settings. For each company (switch company at the "
        "top right), choose the General Manager and the Compliance Manager, then save.",
        "Open Compliance > Configuration > Document Types and review the reminder days and "
        "escalation steps of each type.",
        "Make sure every responsible employee has an Odoo user linked on their employee "
        "record. Without a user they cannot receive reminders, and the document shows a "
        "warning.",
        "Make sure every HR department has a Manager with an Odoo user, so department "
        "escalations have a recipient.",
    ]),

    ("h", "5. Document type settings"),
    ("p", "Every rule is set per document type, so no code change is needed to adjust it."),
    ("table",
     ["Setting", "Meaning", "Example"],
     [
         ["Reminder Days",
          "Days before expiry when the Responsible and Backup employees are reminded.",
          "90,60,30,15,7"],
         ["First Escalation (days) and To",
          "If the renewal has not started by this many days before expiry, notify these people.",
          "30 days: Department Manager and General Manager"],
         ["Second Escalation (days) and To",
          "A second, later escalation step.",
          "15 days: General Manager"],
         ["After Expiry Notify",
          "Who receives a daily alert after the document has expired, until it is renewed.",
          "Department Manager and General Manager"],
         ["Always Notify",
          "Users who receive every reminder and escalation for this type.",
          "The legal officer for contracts"],
     ],
     (44, 82, 48)),
    ("p",
     "Recipient choices are: Nobody, Department Manager, General Manager, or Department "
     "Manager and General Manager. The company Compliance Manager is always added to "
     "escalations and expiry alerts. A change to a type applies to all its documents from "
     "the next daily check."),

    ("h", "6. Registering a document"),
    ("p", "Open Compliance > Documents > New and fill in:"),
    ("b",
     "Document Name, Document Type, Document Number and Issuing Authority",
     "Company, and optionally a Related Partner (supplier, authority or customer)",
     "Vehicle, for vehicle licences and insurance",
     "Issue Date and Expiry Date (the expiry date is required)",
     "Responsible Department, Responsible Employee and Backup Employee",
     "Document Copy: upload the scanned document",
     "Notes, for anything useful for the renewal (fees, required papers, contacts)"),
    ("p",
     "The uploaded copy is also filed in the Documents app under "
     "Company / Legal / Compliance / <Document Type>. That folder is restricted and is not "
     "visible to all employees."),

    ("h", "7. Document statuses"),
    ("table",
     ["Status", "Meaning"],
     [
         ["Valid", "The expiry date is further away than the type's first reminder day."],
         ["Expiring Soon", "The document is inside the reminder window (for example the last 90 days)."],
         ["Expired", "The expiry date has passed."],
         ["Under Renewal", "Someone clicked Start Renewal. Reminders and escalations stop."],
         ["Renewed", "A new version was registered. The old one is kept as history."],
     ],
     (40, 134)),
    ("p", "The status updates automatically every day and whenever the expiry date changes."),

    ("h", "8. Reminders and escalation"),
    ("p", "Every day Odoo checks every current document:"),
    ("b",
     "Reminder: when the days left reach a reminder day, the Responsible and Backup employees "
     "(and Always Notify users) receive a message, in the Odoo inbox or by email depending on "
     "their preferences. A \"Renew ...\" to-do activity is created for the Responsible employee. "
     "Each reminder day is sent only once.",
     "Escalation: if the document is not Under Renewal when it reaches the first or second "
     "escalation day, the chosen recipients and the Compliance Manager are notified. Each "
     "escalation is sent once.",
     "After expiry: a daily alert goes to the After Expiry recipients, the Compliance Manager "
     "and the Responsible employee until the document is renewed.",
     "Starting the renewal stops reminders and escalations. If the document still expires "
     "while under renewal, the daily expiry alert continues.",
     "Changing the expiry date resets all reminders, so the new date gets a full cycle."),
    ("box", "Example: Import / Export Licence for United (default rules)", [
        "90 days before expiry: reminder to Responsible and Backup, to-do activity created",
        "60 days before: reminder",
        "30 days before: reminder, and first escalation to the Department Manager and the "
        "General Manager if the renewal has not started",
        "15 days before: reminder, and second escalation to the General Manager",
        "7 days before: last reminder",
        "After the expiry date: daily alert until the renewed document is registered",
    ]),

    ("h", "9. Renewing a document"),
    ("steps", [
        "When work on the renewal begins, click Start Renewal. The status becomes Under "
        "Renewal and reminders stop.",
        "When the new document is issued, click Register Renewed Document. A new form opens "
        "already filled from the old one. Enter the new number and dates, upload the new copy "
        "and save.",
        "The old document becomes Renewed, its open activities are closed, and both are linked "
        "in the Versions tab.",
    ]),
    ("p",
     "Cancel Renewal returns the document to its automatic status. Editing the expiry date "
     "directly also works, but registering a new version keeps the full history."),

    ("h", "10. Dashboard and finding documents"),
    ("b",
     "Compliance > Dashboard shows cards grouped by status: Valid, Expiring Soon, Expired, "
     "Under Renewal and Renewed.",
     "Compliance > Documents shows a list in colours: red for expired, orange for expiring "
     "soon, blue for under renewal.",
     "Filters: My Documents, My Departments, Expiring in 30 Days, Expiring in 90 Days, Expired, "
     "Under Renewal, Renewed (History).",
     "Group by Company, Department, Document Type, Category, Responsible or Expiry Month.",
     "Pivot and graph views give management a summary by company and status."),

    ("h", "11. Vehicles"),
    ("p",
     "Vehicle licences and insurance are registered in this module with the vehicle selected. "
     "In the Fleet app, the vehicle form shows a \"Licences & Insurance\" button that opens its "
     "documents, for users who have compliance access. The Vehicle field is shown to Fleet users."),

    ("h", "12. Weekly management summary"),
    ("p",
     "Once a week, the General Manager and the Compliance Manager of each company receive one "
     "email listing every document that is expiring soon, expired or under renewal."),

    ("h", "13. Language"),
    ("p",
     "Menus, fields, buttons and messages follow each user's language (My Preferences > "
     "Language). Arabic users see the module in Arabic and English users in English. Document "
     "type names can be translated from the document type form."),

    ("h", "14. Common questions"),
    ("b",
     "I did not receive a reminder: check that your employee record is linked to your Odoo "
     "user, and check your notification preference and email address.",
     "The department manager was not notified: check that the HR department has a Manager "
     "with an Odoo user.",
     "The General Manager was not notified: set the General Manager for that company in "
     "Compliance > Configuration > Settings.",
     "I cannot see a document: check the company selector at the top right, and that you are "
     "the Responsible or Backup employee, the department manager, or a Compliance Manager.",
     "Testing without waiting a day: an administrator in developer mode can open Settings > "
     "Technical > Scheduled Actions and run \"Compliance Documents: daily reminders and "
     "escalation\"."),

    ("note",
     "This guide describes the Compliance Documents module (anabtawi_compliance_documents) "
     "for Anabtawi Group users. It does not replace official company policies."),
]


# ----------------------------------------------------------------------
# Arabic
# ----------------------------------------------------------------------

AR = [
    ("title", "وثائق الامتثال — دليل المستخدم"),
    ("subtitle",
     "كيف يحفظ أودو جميع الرخص والشهادات والتصاريح والعقود في مكان واحد، ويذكّر "
     "المسؤولين قبل انتهائها، ويصعّد الأمر إلى الإدارة إذا لم يبدأ التجديد."),

    ("h", "١. لماذا هذا النظام"),
    ("p",
     "كانت الوثائق المنتهية تُكتشف غالباً عند الحاجة إليها فقط. مثال ذلك انتهاء شهادة "
     "الاستيراد لشركة الوحدة، مما أدى إلى احتجاز شحنة أجبان قادمة من مصر في الجمرك لعدة "
     "أيام. ينقل هذا النظام الشركة من معالجة المشكلة بعد وقوعها إلى منعها قبل حدوثها: "
     "تُسجَّل كل وثيقة لها مدة صلاحية مع تاريخ انتهائها والموظف المسؤول عنها، ويُنبّه "
     "أودو الأشخاص المعنيين في الوقت المناسب."),

    ("h", "٢. ما الذي يغطيه"),
    ("p", "يأتي النظام بأنواع الوثائق التالية، ويستطيع مسؤول النظام إضافة المزيد."),
    ("b",
     "رخصة مصنع / منشأة، ورخصة مهن / رخصة مهنية",
     "رخصة أو شهادة استيراد / تصدير",
     "شهادة منشأ / مستند تجاري",
     "رخصة مركبة وتأمين مركبة",
     "شهادة صحية / جودة / سلامة غذاء",
     "تصريح أو موافقة حكومية / رقابية",
     "بوليصة تأمين، وعقد / اتفاقية",
     "وثيقة تشغيلية أخرى"),

    ("p",
     "اسم كل حقل أو زر أو حالة بالإنجليزية مكتوب بين قوسين، كما يظهر في الشاشة "
     "الإنجليزية، حتى يسهل العثور عليه."),

    ("h", "٣. الأدوار والصلاحيات"),
    ("table",
     ["الدور", "ما يمكنه فعله", "كيف يحصل عليه"],
     [
         ["مسؤول الوثيقة (Document Owner)",
          "يرى ويحدّث الوثائق التي هو مسؤول عنها أو بديل فيها، ويبدأ التجديد ويسجّل الوثيقة "
          "المجددة.",
          "تلقائياً عند اختياره في الموظف المسؤول (Responsible Employee) أو الموظف البديل "
          "(Backup Employee) في وثيقة."],
         ["مدير القسم (Department Manager)",
          "كل ما يستطيعه مسؤول الوثيقة، إضافة إلى قراءة جميع وثائق الأقسام التي يديرها.",
          "تلقائياً: مدير القسم المحدد في قسم الموارد البشرية."],
         ["الإدارة التنفيذية، قراءة فقط (Executive (Read Only))",
          "قراءة جميع الوثائق ولوحة المتابعة للشركات المسموح له بها.",
          "يدوياً. يحصل عليها المدير العام (General Manager) للشركة تلقائياً."],
         ["مدير الامتثال (Compliance Manager)",
          "إنشاء وتعديل وحذف جميع وثائق شركاته، ويستلم جميع التصعيدات والملخص الأسبوعي.",
          "تلقائياً عند تعيينه مدير الامتثال (Compliance Manager) في إعدادات الامتثال."],
         ["مسؤول النظام (Administrator)",
          "إضافة إلى ما سبق، يهيّئ أنواع الوثائق وأيام التذكير وقواعد التصعيد.",
          "يدوياً: الإعدادات ← المستخدمون ← وثائق الامتثال (Compliance Documents)."],
     ],
     (46, 72, 56)),
    ("p",
     "لا يرى المستخدم إلا وثائق الشركات المسموح له بالدخول إليها. التعيين التلقائي يضيف "
     "الصلاحية فقط ولا يزيلها أبداً، ولإزالة شخص يعدّل مسؤول النظام صلاحيات المستخدم."),

    ("h", "٤. الإعداد لأول مرة (مسؤول النظام)"),
    ("steps", [
        "افتح الامتثال (Compliance) ← التهيئة (Configuration) ← الإعدادات (Settings). لكل شركة "
        "(بدّل الشركة من أعلى الشاشة) اختر المدير العام (General Manager) ومدير الامتثال "
        "(Compliance Manager) ثم احفظ.",
        "افتح الامتثال (Compliance) ← التهيئة (Configuration) ← أنواع الوثائق (Document Types) "
        "وراجع أيام التذكير (Reminder Days) وخطوات التصعيد لكل نوع.",
        "تأكد أن لكل موظف مسؤول مستخدماً في أودو مربوطاً بملف الموظف. بدون مستخدم لن تصله "
        "التذكيرات، وتظهر رسالة تنبيه على الوثيقة.",
        "تأكد أن لكل قسم في الموارد البشرية مديراً لديه مستخدم في أودو، حتى يكون لحقل مدير "
        "القسم (Department Manager) مستلم.",
    ]),

    ("h", "٥. إعدادات نوع الوثيقة"),
    ("p", "كل قاعدة تُضبط لكل نوع وثيقة، فلا حاجة لأي تعديل برمجي لتغييرها."),
    ("table",
     ["الإعداد", "المعنى", "مثال"],
     [
         ["أيام التذكير (Reminder Days)",
          "الأيام قبل الانتهاء التي يُذكَّر فيها الموظف المسؤول (Responsible Employee) "
          "والموظف البديل (Backup Employee).",
          "90,60,30,15,7"],
         ["التصعيد الأول: عدد الأيام، وإلى من\n"
          "(First Escalation (days before expiry))\n(First Escalation To)",
          "إذا لم يبدأ التجديد قبل الانتهاء بهذا العدد من الأيام، يُشعَر هؤلاء الأشخاص.",
          "30 يوماً: مدير القسم والمدير العام"],
         ["التصعيد الثاني: عدد الأيام، وإلى من\n"
          "(Second Escalation (days before expiry))\n(Second Escalation To)",
          "خطوة تصعيد ثانية لاحقة.",
          "15 يوماً: المدير العام"],
         ["الإشعار بعد الانتهاء (After Expiry Notify)",
          "من يستلم تنبيهاً يومياً بعد انتهاء الوثيقة حتى تجديدها.",
          "مدير القسم والمدير العام"],
         ["إشعار دائم لـ (Always Notify)",
          "مستخدمون يستلمون كل تذكير وتصعيد لهذا النوع.",
          "المسؤول القانوني للعقود"],
     ],
     (66, 68, 40)),
    ("p",
     "خيارات المستلمين هي: لا أحد (Nobody)، مدير القسم (Department Manager)، المدير العام "
     "(General Manager)، أو مدير القسم والمدير العام (Department Manager and General Manager). "
     "ويُضاف مدير الامتثال (Compliance Manager) للشركة دائماً إلى التصعيدات وتنبيهات الانتهاء. "
     "أي تعديل على النوع يُطبَّق على جميع وثائقه من الفحص اليومي التالي."),

    ("h", "٦. تسجيل وثيقة"),
    ("p", "افتح الامتثال (Compliance) ← الوثائق (Documents) ← جديد (New)، وأدخل:"),
    ("b",
     "اسم الوثيقة (Document Name)، ونوع الوثيقة (Document Type)، ورقم الوثيقة "
     "(Document Number)، وجهة الإصدار (Issuing Authority)",
     "الشركة (Company)، واختيارياً الجهة المرتبطة (Related Partner): مورد أو جهة رسمية أو عميل",
     "المركبة (Vehicle)، لرخص المركبات وتأمينها",
     "تاريخ الإصدار (Issue Date) وتاريخ الانتهاء (Expiry Date). اترك تاريخ الانتهاء فارغاً "
     "إذا كانت الوثيقة بلا تاريخ انتهاء",
     "القسم المسؤول (Responsible Department)، والموظف المسؤول (Responsible Employee)، "
     "والموظف البديل (Backup Employee)",
     "نسخة الوثيقة (Document Copy): ارفع النسخة الممسوحة ضوئياً",
     "الملاحظات (Notes): لكل ما يفيد في التجديد، مثل الرسوم والأوراق المطلوبة وجهات الاتصال"),
    ("p",
     "يحسب النظام الأيام حتى الانتهاء (Days to Expiry) تلقائياً. وتُحفظ النسخة المرفوعة أيضاً "
     "في تطبيق المستندات، ويظهر مكانها في حقل الملف في المستندات (File in Documents)، تحت "
     "الشركة / Legal / Compliance / نوع الوثيقة. هذا المجلد مقيّد ولا يظهر لجميع الموظفين."),

    ("h", "٧. حالات الوثيقة"),
    ("p", "تظهر الحالة في حقل الحالة (Status)."),
    ("table",
     ["الحالة", "المعنى"],
     [
         ["سارية (Valid)", "تاريخ الانتهاء أبعد من أول يوم تذكير لنوع الوثيقة."],
         ["قريبة الانتهاء (Expiring Soon)", "الوثيقة داخل فترة التذكير (مثلاً آخر 90 يوماً)."],
         ["منتهية (Expired)", "تجاوزت تاريخ انتهائها."],
         ["قيد التجديد (Under Renewal)",
          "ضغط أحدهم على بدء التجديد (Start Renewal)، فتتوقف التذكيرات والتصعيدات، "
          "ويظهر تاريخ بدء التجديد (Renewal Started On)."],
         ["مجددة (Renewed)", "سُجّلت نسخة جديدة، وتبقى القديمة للسجل."],
         ["بدون تاريخ انتهاء (No Expiry)", "الوثيقة بلا تاريخ انتهاء، فلا تُرسل لها تذكيرات."],
     ],
     (52, 122)),
    ("p", "تتحدّث الحالة تلقائياً كل يوم وعند تغيير تاريخ الانتهاء (Expiry Date)."),

    ("h", "٨. التذكير والتصعيد"),
    ("p", "يفحص أودو كل يوم جميع الوثائق الحالية:"),
    ("b",
     "التذكير: عندما تصل الأيام حتى الانتهاء (Days to Expiry) إلى أحد أيام التذكير "
     "(Reminder Days)، يستلم الموظف المسؤول (Responsible Employee) والموظف البديل "
     "(Backup Employee) ومستخدمو إشعار دائم لـ (Always Notify) رسالة في صندوق أودو أو "
     "بالبريد الإلكتروني حسب تفضيلاتهم، ويُنشأ نشاط تجديد للموظف المسؤول. يُرسل كل يوم "
     "تذكير مرة واحدة فقط.",
     "التصعيد: إذا لم تكن الوثيقة قيد التجديد (Under Renewal) عند الوصول إلى يوم التصعيد "
     "الأول (First Escalation To) أو الثاني (Second Escalation To)، يُشعَر المستلمون المحددون "
     "ومدير الامتثال (Compliance Manager). يُرسل كل تصعيد مرة واحدة.",
     "بعد الانتهاء: يُرسل تنبيه يومي إلى مستلمي الإشعار بعد الانتهاء (After Expiry Notify) "
     "ومدير الامتثال (Compliance Manager) والموظف المسؤول (Responsible Employee) حتى تجديد "
     "الوثيقة.",
     "بدء التجديد (Start Renewal) يوقف التذكيرات والتصعيدات. وإذا انتهت الوثيقة وهي قيد "
     "التجديد، يستمر تنبيه الانتهاء اليومي.",
     "تغيير تاريخ الانتهاء (Expiry Date) يعيد ضبط جميع التذكيرات، فيبدأ التاريخ الجديد "
     "دورة كاملة."),
    ("box", "مثال: رخصة استيراد / تصدير لشركة الوحدة (القواعد الافتراضية)", [
        "قبل الانتهاء بـ 90 يوماً: تذكير للمسؤول والبديل، وإنشاء نشاط متابعة",
        "قبل الانتهاء بـ 60 يوماً: تذكير",
        "قبل الانتهاء بـ 30 يوماً: تذكير، وتصعيد أول إلى مدير القسم والمدير العام إذا لم "
        "يبدأ التجديد",
        "قبل الانتهاء بـ 15 يوماً: تذكير، وتصعيد ثانٍ إلى المدير العام",
        "قبل الانتهاء بـ 7 أيام: آخر تذكير",
        "بعد تاريخ الانتهاء: تنبيه يومي حتى تسجيل الوثيقة المجددة",
    ]),

    ("h", "٩. تجديد الوثيقة"),
    ("steps", [
        "عند البدء بإجراءات التجديد اضغط بدء التجديد (Start Renewal)، فتصبح الحالة قيد "
        "التجديد (Under Renewal) وتتوقف التذكيرات.",
        "عند صدور الوثيقة الجديدة اضغط تسجيل الوثيقة المجددة (Register Renewed Document). "
        "يُفتح نموذج جديد معبأ من الوثيقة القديمة، أدخل رقم الوثيقة (Document Number) "
        "وتاريخ الإصدار (Issue Date) وتاريخ الانتهاء (Expiry Date) الجديدة، وارفع نسخة "
        "الوثيقة (Document Copy) الجديدة ثم احفظ.",
        "تصبح الوثيقة القديمة مجددة (Renewed)، وتُغلق أنشطتها المفتوحة، وتُربط الوثيقتان في "
        "تبويب النسخ (Versions): النسخة السابقة (Previous Version) في الوثيقة الجديدة، "
        "وجُدّدت بواسطة (Renewed By) في الوثيقة القديمة.",
    ]),
    ("p",
     "زر إلغاء التجديد (Cancel Renewal) يعيد الوثيقة إلى حالتها التلقائية. يمكن أيضاً تعديل "
     "تاريخ الانتهاء (Expiry Date) مباشرة، لكن تسجيل نسخة جديدة يحافظ على السجل الكامل."),

    ("h", "١٠. لوحة المتابعة والبحث عن الوثائق"),
    ("b",
     "الامتثال (Compliance) ← لوحة المتابعة (Dashboard) تعرض بطاقات مجمّعة حسب الحالة "
     "(Status): سارية (Valid)، قريبة الانتهاء (Expiring Soon)، منتهية (Expired)، قيد التجديد "
     "(Under Renewal)، مجددة (Renewed)، بدون تاريخ انتهاء (No Expiry).",
     "الامتثال (Compliance) ← الوثائق (Documents) تعرض قائمة ملوّنة: الأحمر للمنتهية، "
     "البرتقالي للقريبة من الانتهاء، الأزرق لقيد التجديد.",
     "عوامل التصفية: وثائقي (My Documents)، أقسامي (My Departments)، الحالية (Current)، "
     "تنتهي خلال 30 يوماً (Expiring in 30 Days)، تنتهي خلال 90 يوماً (Expiring in 90 Days)، "
     "منتهية (Expired)، قيد التجديد (Under Renewal)، مجددة - السجل (Renewed (History))، "
     "بدون تاريخ انتهاء (No Expiry)، المؤرشفة (Archived).",
     "التجميع حسب: الشركة (Company)، القسم (Department)، نوع الوثيقة (Document Type)، "
     "الفئة (Category)، المسؤول (Responsible)، شهر الانتهاء (Expiry Month).",
     "عرض الجدول المحوري والرسم البياني يعطي الإدارة ملخصاً حسب الشركة (Company) "
     "والحالة (Status)."),

    ("h", "١١. المركبات"),
    ("p",
     "تُسجَّل رخص المركبات وتأمينها في هذا النظام مع اختيار المركبة (Vehicle). وفي تطبيق "
     "الأسطول يظهر في نموذج المركبة زر الرخص والتأمين (Licences & Insurance) يفتح وثائقها "
     "لمن لديه صلاحية الامتثال. ويظهر حقل المركبة (Vehicle) لمستخدمي الأسطول."),

    ("h", "١٢. الملخص الأسبوعي للإدارة"),
    ("p",
     "مرة كل أسبوع يستلم المدير العام (General Manager) ومدير الامتثال (Compliance Manager) "
     "لكل شركة بريداً إلكترونياً واحداً يضم جميع الوثائق القريبة من الانتهاء أو المنتهية "
     "أو قيد التجديد."),

    ("h", "١٣. اللغة"),
    ("p",
     "القوائم والحقول والأزرار والرسائل تتبع لغة كل مستخدم (تفضيلاتي ← اللغة، "
     "My Preferences ← Language). يرى مستخدمو العربية النظام بالعربية، ومستخدمو الإنجليزية "
     "بالإنجليزية. ويمكن ترجمة أسماء أنواع الوثائق من نموذج نوع الوثيقة."),

    ("h", "١٤. أسئلة شائعة"),
    ("b",
     "لم يصلني تذكير: تأكد أن ملف الموظف مربوط بمستخدمك في أودو، وراجع تفضيل الإشعارات "
     "وعنوان بريدك الإلكتروني.",
     "لم يُشعَر مدير القسم: تأكد أن لقسم الموارد البشرية مديراً لديه مستخدم في أودو، "
     "فيظهر اسمه في حقل مدير القسم (Department Manager) على الوثيقة.",
     "لم يُشعَر المدير العام: حدّد المدير العام (General Manager) لتلك الشركة في الامتثال "
     "(Compliance) ← التهيئة (Configuration) ← الإعدادات (Settings).",
     "لا أرى وثيقة: تحقق من اختيار الشركة (Company) أعلى الشاشة، ومن أنك الموظف المسؤول "
     "(Responsible Employee) أو الموظف البديل (Backup Employee) أو مدير القسم "
     "(Department Manager) أو مدير الامتثال (Compliance Manager).",
     "الاختبار دون انتظار يوم: يمكن لمسؤول النظام في وضع المطوّر فتح الإعدادات ← تقني ← "
     "الإجراءات المجدولة وتشغيل الإجراء التالي يدوياً:"),
    ("p", "Compliance Documents: daily reminders and escalation"),

    ("note",
     "يشرح هذا الدليل نظام وثائق الامتثال (anabtawi_compliance_documents) لمستخدمي مجموعة "
     "عنبتاوي، ولا يغني عن سياسات الشركة الرسمية."),
]


def build(path, lang, header_text, content):
    pdf = GuidePDF(lang, header_text)
    pdf.add_page()
    render(pdf, content)
    pdf.output(str(path))


def main():
    en = OUT_DIR / "Compliance_Documents_Guide_EN.pdf"
    ar = OUT_DIR / "Compliance_Documents_Guide_AR.pdf"
    build(en, "en", "Anabtawi Group — Compliance Documents User Guide", EN)
    build(ar, "ar", "مجموعة عنبتاوي — دليل مستخدم وثائق الامتثال", AR)
    print("Wrote:", en)
    print("Wrote:", ar)


if __name__ == "__main__":
    main()

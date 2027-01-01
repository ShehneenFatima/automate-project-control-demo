"""Project report as a PDF (fpdf2): summary, schedule with Gantt chart and delays, sourcing, stages, delivery.

build_pdf() takes plain data prepared by project_control.project_report_data(), so this file has no
Streamlit or database code.
"""
from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

from fpdf import FPDF

LOGO = Path(__file__).parent / "assets" / "automate_logo.png"
INK, MUTED, LINE = (28, 35, 51), (102, 102, 102), (215, 220, 230)
BLUE, RED, PLANNED, HEAD = (37, 125, 224), (236, 70, 71), (207, 223, 245), (243, 245, 251)
_REPLACE = {"—": "-", "–": "-", "→": "->", "’": "'", "‘": "'", "“": '"', "”": '"', "…": "...", "✎": "", "•": "·",
            "≥": ">=", "≤": "<="}


def _t(value) -> str:
    """Text the built-in PDF fonts can print (Latin-1)."""
    text = "" if value is None else str(value)
    for old, new in _REPLACE.items():
        text = text.replace(old, new)
    return text.encode("latin-1", "replace").decode("latin-1")


def _d(value) -> str:
    return value.strftime("%d %b %Y") if isinstance(value, date) else ("" if value is None else _t(value))


class _Report(FPDF):
    def __init__(self, title: str, generated: str):
        super().__init__(format="A4")
        self.report_title, self.generated = title, generated
        self.set_auto_page_break(True, margin=16)
        self.set_margins(14, 14, 14)

    def header(self):
        if LOGO.exists():
            self.image(str(LOGO), x=14, y=9, h=9)
        self.set_xy(60, 9)
        self.set_font("Helvetica", "B", 10)
        self.set_text_color(*INK)
        self.cell(0, 5, _t(self.report_title), align="R")
        self.set_xy(60, 14)
        self.set_font("Helvetica", "", 8)
        self.set_text_color(*MUTED)
        self.cell(0, 4, _t(self.generated), align="R")
        self.set_draw_color(*LINE)
        self.line(14, 21, self.w - 14, 21)
        self.set_y(25)

    def footer(self):
        self.set_y(-11)
        self.set_font("Helvetica", "", 8)
        self.set_text_color(*MUTED)
        self.cell(0, 5, _t(f"AUTOMATE International · ProjectFlow · page {self.page_no()} of {{nb}}"), align="C")

    # -- building blocks --------------------------------------------------
    def section(self, title: str):
        if self.get_y() > self.h - 40:
            self.add_page()
        self.ln(3)
        self.set_font("Helvetica", "B", 12)
        self.set_text_color(*INK)
        self.cell(0, 7, _t(title), new_x="LMARGIN", new_y="NEXT")
        self.set_draw_color(*BLUE)
        self.set_line_width(0.5)
        self.line(14, self.get_y(), 40, self.get_y())
        self.set_line_width(0.2)
        self.ln(2)

    def pairs(self, items: list[tuple[str, str]], columns: int = 2):
        items = [(k, v) for k, v in items if v not in (None, "")]
        width = (self.w - 28) / columns
        for start in range(0, len(items), columns):
            y = self.get_y()
            heights = []
            for i, (label, value) in enumerate(items[start:start + columns]):
                self.set_xy(14 + i * width, y)
                self.set_font("Helvetica", "", 7.5)
                self.set_text_color(*MUTED)
                self.cell(width - 4, 4, _t(label), new_x="LEFT", new_y="NEXT")
                self.set_font("Helvetica", "", 9.5)
                self.set_text_color(*INK)
                self.multi_cell(width - 4, 4.6, _t(value), new_x="LEFT", new_y="NEXT", align="L")
                heights.append(self.get_y() - y)
            self.set_y(y + max(heights) + 1.5)

    def table(self, headers: list[str], rows: list[list], widths: list[float], align: list[str] | None = None,
              highlight=None):
        align = align or ["L"] * len(headers)
        total = self.w - 28
        widths = [w * total / sum(widths) for w in widths]

        def head():
            self.set_font("Helvetica", "B", 8)
            self.set_fill_color(*HEAD)
            self.set_text_color(*INK)
            for w, h, a in zip(widths, headers, align):
                self.cell(w, 6, _t(h), border="B", fill=True, align=a)
            self.ln()

        head()
        self.set_font("Helvetica", "", 8)
        for row in rows:
            if self.get_y() > self.h - 22:
                self.add_page()
                head()
                self.set_font("Helvetica", "", 8)
            color = highlight(row) if highlight else None
            self.set_text_color(*(color or INK))
            for w, value, a in zip(widths, row, align):
                text = _t(value)
                if self.get_string_width(text) > w - 2:  # cut to fit, ending in "..."
                    while text and self.get_string_width(text + "...") > w - 2:
                        text = text[:-1]
                    text += "..."
                self.cell(w, 5.6, text, border="B", align=a)
            self.ln()
        self.set_text_color(*INK)
        self.set_draw_color(*LINE)

    def gantt(self, rows: list[dict]):
        """rows: stage, plan_start, plan_end, actual_start, actual_end, delay."""
        dates = [d for r in rows for d in (r["plan_start"], r["plan_end"], r["actual_start"], r["actual_end"]) if d]
        if not dates:
            return
        first, last = min(dates), max(max(dates), date.today()) + timedelta(days=1)
        span = max((last - first).days + 1, 1)
        label_w, left = 42, 14
        chart_w = self.w - 28 - label_w
        x0 = left + label_w
        row_h = 6.5
        if self.get_y() + row_h * (len(rows) + 3) > self.h - 18:
            self.add_page()
        top = self.get_y() + 5
        x_of = lambda d: x0 + (d - first).days / span * chart_w  # noqa: E731
        # week ticks
        self.set_font("Helvetica", "", 6.5)
        self.set_text_color(*MUTED)
        self.set_draw_color(235, 238, 244)
        tick = first - timedelta(days=first.weekday())
        step = 7 if span <= 120 else 28
        while tick <= last:
            if tick >= first:
                x = x_of(tick)
                self.line(x, top, x, top + row_h * len(rows))
                self.set_xy(x - 8, top - 5)
                self.cell(16, 4, tick.strftime("%d %b"), align="C")
            tick += timedelta(days=step)
        for i, r in enumerate(rows):
            y = top + i * row_h
            self.set_xy(left, y + 1)
            self.set_font("Helvetica", "", 7.5)
            self.set_text_color(*INK)
            self.cell(label_w - 2, row_h - 2, _t(r["stage"]), align="R")
            if r["plan_start"] and r["plan_end"]:
                self.set_fill_color(*PLANNED)
                self.rect(x_of(r["plan_start"]), y + 1, max(x_of(r["plan_end"] + timedelta(days=1)) -
                                                             x_of(r["plan_start"]), 0.8), row_h - 2, style="F")
            if r["actual_start"] and r["actual_end"]:
                self.set_fill_color(*(RED if r["delay"] else BLUE))
                start, end = min(r["actual_start"], r["actual_end"]), r["actual_end"] + timedelta(days=1)
                self.rect(x_of(start), y + 2.4, max(x_of(end) - x_of(start), 0.8), row_h - 4.8, style="F")
                if r["delay"]:
                    self.set_xy(x_of(end) + 1, y + 1)
                    self.set_text_color(*RED)
                    self.set_font("Helvetica", "B", 7)
                    self.cell(14, row_h - 2, f"+{r['delay']} d")
        # today
        self.set_draw_color(*MUTED)
        x = x_of(date.today())
        y = top
        while y < top + row_h * len(rows):
            self.line(x, y, x, min(y + 1.5, top + row_h * len(rows)))
            y += 3
        self.set_y(top + row_h * len(rows) + 2)
        self.set_font("Helvetica", "", 7)
        self.set_text_color(*MUTED)
        self.cell(0, 4, _t("Light bars: planned · thin bars: actual (red = late) · dotted line: today"),
                  new_x="LMARGIN", new_y="NEXT")
        self.set_draw_color(*LINE)


def build_pdf(data: dict) -> bytes:
    pdf = _Report(f"Project report · {data['project']}", f"Generated {data['generated']} by {data['user']}")
    pdf.alias_nb_pages()
    pdf.add_page()

    pdf.set_font("Helvetica", "B", 17)
    pdf.set_text_color(*INK)
    pdf.multi_cell(0, 8, _t(data["project"]), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 10)
    pdf.set_text_color(*MUTED)
    pdf.cell(0, 6, _t(f"{data['customer']} · {data['status']}"), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)

    pdf.section("Summary")
    pdf.pairs(data["summary"], columns=3)

    if data.get("delay_note"):
        pdf.set_font("Helvetica", "B", 9.5)
        pdf.set_text_color(*(RED if data.get("delay_days") else BLUE))
        pdf.cell(0, 6, _t(data["delay_note"]), new_x="LMARGIN", new_y="NEXT")
        pdf.set_text_color(*INK)

    if data["schedule"]:
        pdf.section("Schedule · Inquiry to PO")
        pdf.gantt(data["schedule"])
        pdf.ln(2)
        pdf.table(["Stage", "Status", "Planned start", "Planned finish", "Actual finish", "Delay"],
                  [[r["stage"], r["status"], _d(r["plan_start"]), _d(r["plan_end"]), _d(r["actual_end_saved"]),
                    f"{r['delay']} d" if r["delay"] else ("0" if r["delay"] == 0 else "")] for r in data["schedule"]],
                  [2.4, 1.4, 1.3, 1.3, 1.3, 0.8], ["L", "L", "L", "L", "L", "R"],
                  highlight=lambda row: RED if row[-1] and row[-1] != "0" else None)

    if data["commercial"]:
        pdf.section("Commercial")
        pdf.pairs(data["commercial"], columns=3)

    if data["sourcing"]:
        pdf.section("Sourcing")
        pdf.table(["Item", "Qty", "Vendor", "Source", "Terms", "Lead time", "Status", "Landed cost (PKR)"],
                  data["sourcing"], [2.4, 0.8, 1.6, 1.0, 1.2, 0.9, 1.3, 1.4],
                  ["L", "R", "L", "L", "L", "R", "L", "R"])
        pdf.ln(1)
        pdf.pairs(data["sourcing_totals"], columns=4)

    if data["feedback"]:
        pdf.section("Client feedback (PO)")
        pdf.pairs(data["feedback"], columns=2)
    if data.get("feedback_log"):
        if not data["feedback"]:
            pdf.section("Client feedback (PO)")
        pdf.table(["Date", "From", "PO status", "Feedback", "Details", "Next follow-up"], data["feedback_log"],
                  [1, 1.3, 1.1, 1.6, 3, 1.1])

    pdf.section("Stages")
    for stage in [s for s in data["stages"] if s["items"]]:
        if pdf.get_y() > pdf.h - 35:
            pdf.add_page()
        pdf.set_font("Helvetica", "B", 9.5)
        pdf.set_text_color(*INK)
        pdf.cell(0, 6, _t(f"{stage['number']}. {stage['title']}  ·  {stage['status']}"), new_x="LMARGIN", new_y="NEXT")
        pdf.pairs(stage["items"], columns=3)
        pdf.set_draw_color(*LINE)
        pdf.line(14, pdf.get_y(), pdf.w - 14, pdf.get_y())
        pdf.ln(1.5)
    rest = [f"{s['number']}. {s['title']} ({s['status']})" for s in data["stages"] if not s["items"]]
    if rest:
        pdf.set_font("Helvetica", "", 8.5)
        pdf.set_text_color(*MUTED)
        pdf.multi_cell(0, 4.6, _t("Nothing recorded yet: " + ", ".join(rest)), new_x="LMARGIN", new_y="NEXT", align="L")
        pdf.set_text_color(*INK)

    if data.get("tests"):
        pdf.section("Acceptance tests (FAT / SAT)")
        for test in data["tests"]:
            if pdf.get_y() > pdf.h - 40:
                pdf.add_page()
            pdf.set_font("Helvetica", "B", 9.5)
            pdf.set_text_color(*INK)
            pdf.cell(0, 6, _t(test["title"]), new_x="LMARGIN", new_y="NEXT")
            pdf.pairs(test["items"], columns=3)
            if test["punch"]:
                pdf.table(["Punch point", "Responsible", "Target", "Status", "Closed on"], test["punch"],
                          [3.4, 1.4, 1, 0.8, 1])
            pdf.ln(1.5)

    if data.get("handover"):
        pdf.section("Handover & client feedback")
        pdf.pairs(data["handover"], columns=3)

    if data["deliveries"]:
        pdf.section("Delivery & testing log")
        pdf.table(["Date", "Activity", "Result", "By", "Details"], data["deliveries"], [1, 2, 1.4, 1.2, 3])

    if data["documents"]:
        pdf.section("Documents on file")
        pdf.table(["File", "Where", "Uploaded", "By"], data["documents"], [3.2, 1.8, 1, 1.2])

    return bytes(pdf.output())


# ---------------------------------------------------------------------------
# Documents for the client to sign: delivery / acceptance certificate and feedback form.
# data: project, customer, po_number, po_date, handover_date, received_by, designation, scope, tests,
# generated (see project_control.client_document_data).
# ---------------------------------------------------------------------------

def _doc_header(pdf: "_Report", title: str, subtitle: str, data: dict) -> None:
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 16)
    pdf.set_text_color(*INK)
    pdf.cell(0, 9, _t(title), new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(*MUTED)
    pdf.multi_cell(0, 4.6, _t(subtitle), new_x="LMARGIN", new_y="NEXT", align="L")
    pdf.ln(2)
    pdf.pairs([("Client", data["customer"]), ("Project", data["project"]),
               ("PO number", data.get("po_number") or "________________"),
               ("PO date", data.get("po_date") or "________________")], columns=2)


def _lines(pdf: "_Report", label: str, count: int = 3) -> None:
    pdf.set_font("Helvetica", "B", 9)
    pdf.set_text_color(*INK)
    pdf.cell(0, 6, _t(label), new_x="LMARGIN", new_y="NEXT")
    pdf.set_draw_color(*LINE)
    for _ in range(count):
        pdf.ln(7)
        pdf.line(14, pdf.get_y(), pdf.w - 14, pdf.get_y())
    pdf.ln(3)


def _signatures(pdf: "_Report", left: str, right: str) -> None:
    if pdf.get_y() > pdf.h - 55:
        pdf.add_page()
    pdf.ln(4)
    width = (pdf.w - 28 - 10) / 2
    y = pdf.get_y()
    for i, title in enumerate((left, right)):
        x = 14 + i * (width + 10)
        pdf.set_xy(x, y)
        pdf.set_font("Helvetica", "B", 9.5)
        pdf.set_text_color(*INK)
        pdf.cell(width, 6, _t(title))
        pdf.set_font("Helvetica", "", 8.5)
        pdf.set_text_color(*MUTED)
        for n, field in enumerate(("Name", "Designation", "Signature", "Date", "Company stamp")):
            yy = y + 11 + n * 9
            pdf.set_xy(x, yy)
            pdf.cell(26, 5, _t(field))
            pdf.set_draw_color(*LINE)
            pdf.line(x + 26, yy + 4.5, x + width, yy + 4.5)
    pdf.set_y(y + 11 + 5 * 9 + 2)


def _tick(pdf: "_Report", x: float, y: float, label: str, checked: bool = False) -> float:
    pdf.set_draw_color(*INK)
    pdf.rect(x, y + 0.8, 3.6, 3.6)
    if checked:
        pdf.set_font("Helvetica", "B", 9)
        pdf.set_xy(x - 0.1, y)
        pdf.cell(3.8, 5, "X", align="C")
    pdf.set_font("Helvetica", "", 9)
    pdf.set_text_color(*INK)
    pdf.set_xy(x + 5, y)
    pdf.cell(pdf.get_string_width(_t(label)) + 2, 5, _t(label))
    return x + 5 + pdf.get_string_width(_t(label)) + 8


def build_certificate(data: dict) -> bytes:
    pdf = _Report("Delivery & acceptance certificate", f"{data['project']} · {data['generated']}")
    pdf.alias_nb_pages()
    _doc_header(pdf, "Delivery & acceptance certificate",
                "Confirmation by the client that the supply / system below was delivered, installed, tested and "
                "handed over by AUTOMATE International.", data)
    pdf.pairs([("Handover date", data.get("handover_date") or "________________"),
               ("Delivery challan / DC no.", data.get("dc_number") or "________________"),
               ("Warranty", data.get("warranty") or "________________")], columns=3)
    pdf.section("Scope delivered")
    pdf.set_font("Helvetica", "", 9.5)
    pdf.set_text_color(*INK)
    pdf.multi_cell(0, 5, _t(data.get("scope") or "_" * 95), new_x="LMARGIN", new_y="NEXT", align="L")
    if data.get("tests"):
        pdf.section("Tests carried out")
        pdf.table(["Test", "Date", "Result", "Witnessed by"], data["tests"], [2.2, 1, 1.8, 2])
    pdf.section("Client confirmation")
    pdf.set_font("Helvetica", "", 9.5)
    pdf.multi_cell(0, 5, _t("We confirm that the above scope has been delivered and handed over to us, and we accept it "
                            "as marked below:"), new_x="LMARGIN", new_y="NEXT", align="L")
    pdf.ln(2)
    x, y = 14, pdf.get_y()
    for option in ("Accepted", "Accepted with remarks (listed below)", "Not accepted"):
        x = _tick(pdf, x, y, option)
    pdf.set_y(y + 9)
    _lines(pdf, "Remarks / open points", 3)
    _signatures(pdf, "For the client", "For AUTOMATE International")
    return bytes(pdf.output())


FEEDBACK_SCALE = ["Excellent", "Good", "Average", "Poor", "Very poor"]


def build_feedback_form(data: dict) -> bytes:
    pdf = _Report("Client feedback form", f"{data['project']} · {data['generated']}")
    pdf.alias_nb_pages()
    _doc_header(pdf, "Client feedback form",
                "Thank you for working with AUTOMATE International. Please rate our work on this project: your "
                "feedback helps us improve.", data)
    pdf.section("Your rating")
    criteria = data["criteria"]
    label_w = 70
    col_w = (pdf.w - 28 - label_w) / len(FEEDBACK_SCALE)
    pdf.set_draw_color(*LINE)
    pdf.set_font("Helvetica", "B", 8)
    pdf.set_fill_color(*HEAD)
    pdf.cell(label_w, 7, "", border="B", fill=True)
    for option in FEEDBACK_SCALE:
        pdf.cell(col_w, 7, _t(option), border="B", fill=True, align="C")
    pdf.ln()
    pdf.set_font("Helvetica", "", 9)
    for criterion in criteria:
        y = pdf.get_y()
        pdf.cell(label_w, 8, _t(criterion), border="B")
        for i in range(len(FEEDBACK_SCALE)):
            pdf.cell(col_w, 8, "", border="B")
            pdf.set_draw_color(*INK)
            pdf.rect(14 + label_w + i * col_w + col_w / 2 - 1.8, y + 2.2, 3.6, 3.6)
            pdf.set_draw_color(*LINE)
        pdf.ln()
    pdf.ln(4)
    pdf.set_font("Helvetica", "B", 9)
    pdf.cell(0, 6, _t("Would you recommend AUTOMATE International to others?"), new_x="LMARGIN", new_y="NEXT")
    x, y = 14, pdf.get_y()
    for option in ("Yes", "Maybe", "No"):
        x = _tick(pdf, x, y, option)
    pdf.set_y(y + 9)
    _lines(pdf, "What did we do well?", 2)
    _lines(pdf, "What can we improve?", 2)
    _signatures(pdf, "Feedback given by (client)", "Received by (AUTOMATE)")
    return bytes(pdf.output())

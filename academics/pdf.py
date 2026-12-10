"""Report cards as downloadable PDF files, one A4 page per student."""
from io import BytesIO
from xml.sax.saxutils import escape

from django.conf import settings
from django.utils.text import slugify
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

_styles = getSampleStyleSheet()
BODY = ParagraphStyle("body", parent=_styles["Normal"], fontSize=9.5, leading=13)
SMALL = ParagraphStyle("small", parent=BODY, fontSize=8.5, leading=11, textColor=colors.HexColor("#555555"))
CELL = ParagraphStyle("cell", parent=BODY, fontSize=8.5, leading=10.5)
TITLE = ParagraphStyle("title", parent=_styles["Title"], fontSize=16, leading=19, alignment=0, spaceAfter=2)


def _t(value, default=""):
    """Escape any value for use inside a Paragraph."""
    return escape(str(value)) if value not in (None, "") else default


def _num(value, places=0):
    return "" if value is None else f"{value:,.{places}f}"


def _mark(m):
    if not m:
        return ""
    return _num(m.score) if m.score is not None else _t(m.level)


def _header(r):
    s = r["student"]
    curriculum = "CBC" if r["is_cbc"] else "8-4-4"
    left = [Paragraph(_t(settings.SCHOOL_NAME), TITLE),
            Paragraph(f"{_t(s.institution)} · {_t(r['term'])} report ({curriculum})", SMALL)]
    photo = None
    if s.photo:
        try:
            photo = Image(s.photo.path, width=22 * mm, height=26 * mm, kind="proportional")
        except Exception:  # missing or unreadable file: the card is still useful without it
            photo = None
    t = Table([[left, photo or ""]], colWidths=[None, 26 * mm])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("ALIGN", (1, 0), (1, 0), "RIGHT"),
                           ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    return t


def _marks_table(r):
    exams = r["exams"]
    head = ["Subject", *[_t(e.name) for e in exams], "Term %", "Level" if r["is_cbc"] else "Grade", "Remarks"]
    rows = [[Paragraph(f"<b>{h}</b>", CELL) for h in head]]
    for line in r["lines"]:
        level = _t(line["level"])
        if line["band"] and line["band"].description:
            level += f' <font color="#666666">{_t(line["band"].description)}</font>'
        rows.append([Paragraph(_t(line["subject"]), CELL), *[_mark(m) for m in line["per_exam"]],
                     _num(line["percent"]), Paragraph(level, CELL), Paragraph(_t(line["comment"]), CELL)])
    rows.append([Paragraph("<b>Average</b>", CELL), *["" for _ in exams], _num(r["mean"], 1),
                 Paragraph(f"<b>{_t(r['grade'].label) if r['grade'] else ''}</b>", CELL), ""])

    width = A4[0] - 30 * mm
    exam_w = 16 * mm
    fixed = 38 * mm + exam_w * len(exams) + 16 * mm + 30 * mm
    widths = [38 * mm, *[exam_w] * len(exams), 16 * mm, 30 * mm, max(width - fixed, 25 * mm)]
    first_num, last_num = 1, len(exams) + 1
    t = Table(rows, colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#BBBBBB")),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EEF1F5")),
        ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#F6F6F6")),
        ("ALIGN", (first_num, 1), (last_num, -1), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
    ]))
    return t


def _card(r):
    s, c, att = r["student"], r["comment"], r["attendance"]
    ident = f"<b>{_t(s.full_name)}</b> · Adm. {_t(s.admission_no)}"
    if s.upi:
        ident += f" · UPI {_t(s.upi)}"
    ident += f" · {_t(s.stream)}"

    standing = []
    if r["stream_position"]:
        standing.append(f"Position in class: <b>{r['stream_position']}</b> of {r['stream_out_of']}")
    if r["position"]:
        standing.append(f"Position in grade: <b>{r['position']}</b> of {r['out_of']}")
    standing.append(f"Attendance: {att['present']} of {att['days']} days")
    if c and c.conduct:
        standing.append(f"Conduct: {_t(c.conduct)}")

    footer = f"Fee balance: {settings.CURRENCY} {_num(r['fee_balance'])}"
    if c and c.next_term_opens:
        footer += f" · Next term opens {c.next_term_opens:%d %B %Y}".replace(" 0", " ")

    return [
        _header(r), Spacer(1, 4 * mm),
        Paragraph(ident, BODY), Spacer(1, 3 * mm),
        _marks_table(r), Spacer(1, 4 * mm),
        Paragraph(" · ".join(standing), BODY), Spacer(1, 3 * mm),
        Paragraph(f"<b>Class teacher:</b> {_t(c and c.class_teacher_comment, '—')}", BODY), Spacer(1, 2 * mm),
        Paragraph(f"<b>Principal:</b> {_t(c and c.principal_comment, '—')}", BODY), Spacer(1, 4 * mm),
        Paragraph(footer, SMALL),
    ]


def report_cards_pdf(reports, title="Report cards"):
    """Return PDF bytes with one page per report from academics.services.term_report."""
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, title=title, author=settings.SCHOOL_NAME,
                            leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm, bottomMargin=15 * mm)
    story = []
    for i, r in enumerate(reports):
        if i:
            story.append(PageBreak())
        story.extend(_card(r))
    if not story:
        story.append(Paragraph("No students.", BODY))
    doc.build(story)
    return buf.getvalue()


def pdf_filename(*parts):
    return "-".join(slugify(str(p)) for p in parts if p) + ".pdf"

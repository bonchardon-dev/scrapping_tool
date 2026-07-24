"""Generate human-readable Word (.docx) and PDF reports from scraped items.

Both reports group results by language then region, show a summary table, and
list every item with its date, headline (clickable link), and source. They are
meant for non-technical readers, not spreadsheets.

Fonts: PDF output uses the bundled DejaVuSans (Latin + Cyrillic, covers English,
Russian, Ukrainian, Polish, French) plus reportlab's built-in CJK CID fonts
(Japanese and Simplified Chinese), so every language renders correctly.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from scrapers.base import NewsItem

LANG_NAMES = {
    "uk": "Ukrainian",
    "en": "English",
    "ru": "Russian",
    "pl": "Polish",
    "fr": "French",
    "ja": "Japanese",
    "zh": "Chinese",
    "": "Other",
}

FONT_DIR = Path(__file__).parent / "assets" / "fonts"


def _fmt_date(iso: str) -> str:
    try:
        dt = datetime.fromisoformat(iso).astimezone(timezone.utc)
        return dt.strftime("%d %b %Y, %H:%M UTC")
    except Exception:
        return iso


def _lang_label(code: str) -> str:
    name = LANG_NAMES.get(code, code.upper() or "Other")
    return name + (f" ({code})" if code else "")


def _group(items: list[NewsItem]) -> dict[str, dict[str, list[NewsItem]]]:
    grouped: dict[str, dict[str, list[NewsItem]]] = defaultdict(lambda: defaultdict(list))
    for it in items:
        grouped[it.lang or ""][it.region or "-"].append(it)
    return grouped


def _sorted_langs(grouped: dict) -> list[str]:
    # Known languages first (in a friendly order), "Other" last.
    order = ["uk", "en", "ru", "pl", "fr", "ja", "zh"]
    known = [c for c in order if c in grouped]
    rest = sorted(c for c in grouped if c not in order and c != "")
    tail = [""] if "" in grouped else []
    return known + rest + tail


# --------------------------------------------------------------------------- #
# Word (.docx)
# --------------------------------------------------------------------------- #
def write_docx(items: list[NewsItem], path: str, topic: str = "") -> None:
    from docx import Document
    from docx.shared import Pt, RGBColor
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement

    doc = Document()
    accent = RGBColor(0x0F, 0x62, 0xFE)

    # Title
    title = doc.add_heading("News tracking report", level=0)
    if topic:
        p = doc.add_paragraph()
        run = p.add_run(f"Topic: {topic}")
        run.bold = True
    generated = datetime.now(timezone.utc).strftime("%d %b %Y, %H:%M UTC")
    doc.add_paragraph(f"Total items found: {len(items)}   |   Generated: {generated}")

    grouped = _group(items)

    # Summary table
    doc.add_heading("Summary", level=1)
    table = doc.add_table(rows=1, cols=3)
    table.style = "Light Grid Accent 1"
    hdr = table.rows[0].cells
    hdr[0].text, hdr[1].text, hdr[2].text = "Language", "Region", "Items"
    for lang in _sorted_langs(grouped):
        for region in sorted(grouped[lang]):
            row = table.add_row().cells
            row[0].text = _lang_label(lang)
            row[1].text = region
            row[2].text = str(len(grouped[lang][region]))

    if not items:
        doc.add_paragraph("No matching items were found for this period.")

    # Detailed sections
    def add_hyperlink(paragraph, url, text):
        """Add a real clickable hyperlink to a docx paragraph."""
        part = paragraph.part
        r_id = part.relate_to(
            url,
            "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink",
            is_external=True,
        )
        hyperlink = OxmlElement("w:hyperlink")
        hyperlink.set(qn("r:id"), r_id)
        new_run = OxmlElement("w:r")
        rpr = OxmlElement("w:rPr")
        color = OxmlElement("w:color")
        color.set(qn("w:val"), "0F43BE")
        rpr.append(color)
        u = OxmlElement("w:u")
        u.set(qn("w:val"), "single")
        rpr.append(u)
        new_run.append(rpr)
        t = OxmlElement("w:t")
        t.text = text
        new_run.append(t)
        hyperlink.append(new_run)
        paragraph._p.append(hyperlink)
        return hyperlink

    for lang in _sorted_langs(grouped):
        doc.add_heading(_lang_label(lang), level=1)
        for region in sorted(grouped[lang]):
            region_items = sorted(
                grouped[lang][region], key=lambda i: i.date, reverse=True
            )
            h = doc.add_heading(f"{region} — {len(region_items)} item(s)", level=2)
            for it in region_items:
                r = it.to_row()
                date_p = doc.add_paragraph()
                date_run = date_p.add_run(_fmt_date(r["date"]))
                date_run.italic = True
                date_run.font.size = Pt(9)
                date_run.font.color.rgb = RGBColor(0x77, 0x77, 0x77)

                link_p = doc.add_paragraph()
                headline = r["news"] or "(no title)"
                if r["link"]:
                    add_hyperlink(link_p, r["link"], headline)
                else:
                    link_p.add_run(headline)

                if r["source"]:
                    src_p = doc.add_paragraph()
                    src_run = src_p.add_run(f"Source: {r['source']}")
                    src_run.font.size = Pt(8)
                    src_run.font.color.rgb = RGBColor(0x99, 0x99, 0x99)

    Path(path).parent.mkdir(parents=True, exist_ok=True)
    doc.save(path)


# --------------------------------------------------------------------------- #
# PDF
# --------------------------------------------------------------------------- #
def write_pdf(items: list[NewsItem], path: str, topic: str = "") -> None:
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import (
        Paragraph,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )
    from xml.sax.saxutils import escape

    # Register fonts.
    pdfmetrics.registerFont(TTFont("DejaVu", str(FONT_DIR / "DejaVuSans.ttf")))
    pdfmetrics.registerFont(TTFont("DejaVu-Bold", str(FONT_DIR / "DejaVuSans-Bold.ttf")))
    try:
        pdfmetrics.registerFont(UnicodeCIDFont("HeiseiKakuGo-W5"))
        jp_font = "HeiseiKakuGo-W5"
    except Exception:
        jp_font = "DejaVu"
    try:
        pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
        zh_font = "STSong-Light"
    except Exception:
        zh_font = jp_font  # Japanese CID font also covers most Han characters

    def cjk_font(lang: str) -> str:
        if lang == "ja":
            return jp_font
        if lang == "zh":
            return zh_font
        return "DejaVu"

    accent = colors.HexColor("#0f62fe")
    link_col = colors.HexColor("#0f43be")
    grey = colors.HexColor("#777777")

    base = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=base["Title"], fontName="DejaVu-Bold",
                        fontSize=20, textColor=colors.HexColor("#1a1a1a"),
                        alignment=TA_LEFT, spaceAfter=6)
    meta = ParagraphStyle("meta", fontName="DejaVu", fontSize=10, textColor=grey,
                          spaceAfter=14)
    sec = ParagraphStyle("sec", fontName="DejaVu-Bold", fontSize=15,
                         textColor=colors.HexColor("#1a1a1a"), spaceBefore=16,
                         spaceAfter=4)
    sub = ParagraphStyle("sub", fontName="DejaVu-Bold", fontSize=11,
                         textColor=accent, spaceBefore=10, spaceAfter=4)
    date_s = ParagraphStyle("date", fontName="DejaVu", fontSize=8, textColor=grey)

    def item_style(lang: str) -> ParagraphStyle:
        return ParagraphStyle(
            f"item_{lang or 'x'}",
            fontName=cjk_font(lang),
            fontSize=10.5, leading=14, textColor=link_col, spaceAfter=1,
        )

    def src_style(lang: str) -> ParagraphStyle:
        return ParagraphStyle(
            f"src_{lang or 'x'}",
            fontName=cjk_font(lang),
            fontSize=8, textColor=colors.HexColor("#999999"), spaceAfter=6,
        )

    grouped = _group(items)
    story: list = []

    story.append(Paragraph("News tracking report", h1))
    generated = datetime.now(timezone.utc).strftime("%d %b %Y, %H:%M UTC")
    topic_line = f"Topic: <b>{escape(topic)}</b><br/>" if topic else ""
    story.append(Paragraph(
        f"{topic_line}Total items found: <b>{len(items)}</b> &nbsp;|&nbsp; Generated: {generated}",
        meta,
    ))

    # Summary table
    data = [["Language", "Region", "Items"]]
    for lang in _sorted_langs(grouped):
        for region in sorted(grouped[lang]):
            data.append([_lang_label(lang), region, str(len(grouped[lang][region]))])
    tbl = Table(data, colWidths=[70 * mm, 70 * mm, 25 * mm])
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), accent),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, -1), "DejaVu"),
        ("FONTNAME", (0, 0), (-1, 0), "DejaVu-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("ALIGN", (2, 0), (2, -1), "RIGHT"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f2f4f8")]),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#dddddd")),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.append(tbl)
    story.append(Spacer(1, 10))

    if not items:
        story.append(Paragraph("No matching items were found for this period.", meta))

    for lang in _sorted_langs(grouped):
        story.append(Paragraph(escape(_lang_label(lang)), sec))
        istyle = item_style(lang)
        sstyle = src_style(lang)
        for region in sorted(grouped[lang]):
            region_items = sorted(
                grouped[lang][region], key=lambda i: i.date, reverse=True
            )
            story.append(Paragraph(f"{escape(region)} — {len(region_items)} item(s)", sub))
            for it in region_items:
                r = it.to_row()
                story.append(Paragraph(escape(_fmt_date(r["date"])), date_s))
                headline = escape(r["news"] or "(no title)")
                if r["link"]:
                    link = escape(r["link"], {'"': "&quot;"})
                    story.append(Paragraph(
                        f'<link href="{link}" color="#0f43be">{headline}</link>', istyle
                    ))
                else:
                    story.append(Paragraph(headline, istyle))
                if r["source"]:
                    story.append(Paragraph(f"Source: {escape(r['source'])}", sstyle))

    Path(path).parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(
        path, pagesize=A4,
        leftMargin=18 * mm, rightMargin=18 * mm,
        topMargin=18 * mm, bottomMargin=18 * mm,
        title="News tracking report",
    )
    doc.build(story)

"""Write scraped news to a file.

The primary requested format is a table with three columns: date, news, link.
Both CSV and JSON are supported; CSV is the default.
"""

from __future__ import annotations

import csv
import html
import json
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

CORE_FIELDS = ["date", "news", "link"]
ALL_FIELDS = ["date", "news", "link", "lang", "region", "source", "author"]


def write_csv(items: list[NewsItem], path: str, include_meta: bool = True) -> None:
    fields = ALL_FIELDS if include_meta else CORE_FIELDS
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for item in items:
            writer.writerow(item.to_row())


def write_json(items: list[NewsItem], path: str, include_meta: bool = True) -> None:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    for item in items:
        row = item.to_row()
        if not include_meta:
            row = {k: row[k] for k in CORE_FIELDS}
        rows.append(row)
    out.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")


def _fmt_date(iso: str) -> str:
    """Turn an ISO timestamp into a friendly '24 Jul 2026, 14:07 UTC'."""
    try:
        dt = datetime.fromisoformat(iso).astimezone(timezone.utc)
        return dt.strftime("%d %b %Y, %H:%M UTC")
    except Exception:
        return iso


def write_html(items: list[NewsItem], path: str, topic: str = "") -> None:
    """Write a self-contained, non-technical HTML report.

    Results are grouped by language then region, with clickable links and a
    summary table at the top. Opens in any web browser.
    """
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)

    # Group items: lang -> region -> [items]
    grouped: dict[str, dict[str, list[NewsItem]]] = defaultdict(lambda: defaultdict(list))
    for it in items:
        grouped[it.lang or ""][it.region or "-"].append(it)

    def lang_label(code: str) -> str:
        name = LANG_NAMES.get(code, code.upper() or "Other")
        return f"{name}" + (f" ({code})" if code else "")

    generated = datetime.now(timezone.utc).strftime("%d %b %Y, %H:%M UTC")
    total = len(items)

    parts: list[str] = []
    parts.append(f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>News tracking report</title>
<style>
  :root {{ color-scheme: light; }}
  * {{ box-sizing: border-box; }}
  body {{ font-family: -apple-system, Segoe UI, Roboto, Helvetica, Arial, sans-serif;
    margin: 0; background: #f5f6f8; color: #1a1a1a; line-height: 1.5; }}
  .wrap {{ max-width: 900px; margin: 0 auto; padding: 32px 20px 64px; }}
  header {{ border-bottom: 3px solid #0f62fe; padding-bottom: 16px; margin-bottom: 24px; }}
  h1 {{ font-size: 24px; margin: 0 0 8px; }}
  .meta {{ color: #555; font-size: 14px; }}
  .summary {{ width: 100%; border-collapse: collapse; margin: 20px 0 32px;
    background: #fff; border-radius: 8px; overflow: hidden; box-shadow: 0 1px 3px rgba(0,0,0,.08); }}
  .summary th, .summary td {{ text-align: left; padding: 10px 14px; border-bottom: 1px solid #eee; font-size: 14px; }}
  .summary th {{ background: #0f62fe; color: #fff; }}
  .summary td.num {{ text-align: right; font-variant-numeric: tabular-nums; }}
  h2 {{ font-size: 19px; margin: 32px 0 4px; }}
  h3 {{ font-size: 15px; color: #0f62fe; margin: 18px 0 8px; text-transform: uppercase; letter-spacing: .04em; }}
  .item {{ background: #fff; border-radius: 8px; padding: 14px 16px; margin-bottom: 10px;
    box-shadow: 0 1px 2px rgba(0,0,0,.06); }}
  .item .date {{ font-size: 12px; color: #777; margin-bottom: 4px; }}
  .item a {{ color: #0f43be; text-decoration: none; font-weight: 600; font-size: 15px; }}
  .item a:hover {{ text-decoration: underline; }}
  .item .src {{ font-size: 12px; color: #999; margin-top: 4px; }}
  footer {{ margin-top: 40px; font-size: 12px; color: #999; text-align: center; }}
</style>
</head>
<body>
<div class="wrap">
<header>
  <h1>News tracking report</h1>
  <div class="meta">
    {"Topic: <strong>" + html.escape(topic) + "</strong><br>" if topic else ""}
    Total items found: <strong>{total}</strong> &middot; Generated: {generated}
  </div>
</header>
""")

    # Summary table
    parts.append('<table class="summary"><thead><tr><th>Language</th><th>Region</th><th style="text-align:right">Items</th></tr></thead><tbody>')
    for lang in sorted(grouped, key=lambda c: (c == "", c)):
        for region in sorted(grouped[lang]):
            n = len(grouped[lang][region])
            parts.append(
                f"<tr><td>{html.escape(lang_label(lang))}</td>"
                f"<td>{html.escape(region)}</td>"
                f'<td class="num">{n}</td></tr>'
            )
    parts.append("</tbody></table>")

    if total == 0:
        parts.append("<p>No matching items were found for this period.</p>")

    # Detailed sections
    for lang in sorted(grouped, key=lambda c: (c == "", c)):
        parts.append(f"<h2>{html.escape(lang_label(lang))}</h2>")
        for region in sorted(grouped[lang]):
            region_items = sorted(
                grouped[lang][region], key=lambda i: i.date, reverse=True
            )
            parts.append(f"<h3>{html.escape(region)} &middot; {len(region_items)} item(s)</h3>")
            for it in region_items:
                row = it.to_row()
                text = html.escape(row["news"]) or "(no title)"
                link = html.escape(row["link"])
                src = html.escape(row["source"] or "")
                parts.append(
                    '<div class="item">'
                    f'<div class="date">{_fmt_date(row["date"])}</div>'
                    + (f'<a href="{link}" target="_blank" rel="noopener">{text}</a>'
                       if link else f"<span>{text}</span>")
                    + (f'<div class="src">Source: {src}</div>' if src else "")
                    + "</div>"
                )

    parts.append(
        '<footer>Generated by the news tracking tool. '
        "Click any headline to open the original article.</footer>"
        "</div></body></html>"
    )

    out.write_text("\n".join(parts), encoding="utf-8")


def write_output(
    items: list[NewsItem],
    path: str,
    fmt: str = "csv",
    include_meta: bool = True,
    topic: str = "",
) -> None:
    if fmt == "json":
        write_json(items, path, include_meta)
    elif fmt == "html":
        write_html(items, path, topic=topic)
    elif fmt == "docx":
        from report_docs import write_docx

        write_docx(items, path, topic=topic)
    elif fmt == "pdf":
        from report_docs import write_pdf

        write_pdf(items, path, topic=topic)
    else:
        write_csv(items, path, include_meta)

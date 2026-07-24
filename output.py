"""Write scraped news to a file.

The primary requested format is a table with three columns: date, news, link.
Both CSV and JSON are supported; CSV is the default.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

from scrapers.base import NewsItem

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


def write_output(
    items: list[NewsItem],
    path: str,
    fmt: str = "csv",
    include_meta: bool = True,
) -> None:
    if fmt == "json":
        write_json(items, path, include_meta)
    else:
        write_csv(items, path, include_meta)

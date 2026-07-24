"""General news scraper backed by Google News RSS.

Google News exposes a public RSS search endpoint that requires no API key and
supports both topic search and date filtering via ``after:``/``before:``
operators. This makes it a reliable free default for general news.
"""

from __future__ import annotations

from datetime import datetime, timezone
from urllib.parse import quote_plus

import feedparser
from dateutil import parser as date_parser

from .base import BaseScraper, NewsItem

GOOGLE_NEWS_RSS = "https://news.google.com/rss/search?q={query}&hl={hl}&gl={gl}&ceid={ceid}"


class GoogleNewsScraper(BaseScraper):
    name = "news"

    def __init__(
        self,
        *,
        lang: str = "en",
        region: str = "United States",
        hl: str = "en-US",
        gl: str = "US",
        ceid: str = "US:en",
        match_mode: str = "all",
        match_terms: str | None = None,
        verbose: bool = False,
    ) -> None:
        super().__init__(verbose=verbose)
        self.lang = lang
        self.region = region
        self.hl = hl
        self.gl = gl
        self.ceid = ceid
        self.match_mode = match_mode
        # Local title filter. When None, the search ``topic`` is used (default,
        # single-language behaviour). When set (possibly ""), it overrides the
        # local filter so the full search query is NOT re-applied token-by-token
        # to titles. An empty string means "keep everything the search returned".
        self.match_terms = match_terms

    def scrape(
        self,
        topic: str,
        since: datetime,
        until: datetime,
        limit: int = 200,
    ) -> list[NewsItem]:
        # Google News supports after:/before: date operators (YYYY-MM-DD).
        query = topic or "news"
        query += f" after:{since.date().isoformat()} before:{until.date().isoformat()}"
        url = GOOGLE_NEWS_RSS.format(
            query=quote_plus(query), hl=self.hl, gl=self.gl, ceid=self.ceid
        )
        self.log(f"[{self.lang}/{self.region}] fetching {url}")

        feed = feedparser.parse(url)
        if getattr(feed, "bozo", 0) and not feed.entries:
            self.log(f"feed parse warning: {getattr(feed, 'bozo_exception', 'unknown')}")

        items: list[NewsItem] = []
        for entry in feed.entries[:limit]:
            when = self._entry_date(entry)
            if when is None or not self.in_range(when, since, until):
                continue

            source_name = ""
            if getattr(entry, "source", None) and getattr(entry.source, "title", None):
                source_name = entry.source.title

            title = getattr(entry, "title", "").strip()
            filter_text = topic if self.match_terms is None else self.match_terms
            if not self.matches_topic(title, filter_text, mode=self.match_mode):
                continue

            items.append(
                NewsItem(
                    date=when,
                    text=title,
                    link=getattr(entry, "link", ""),
                    source=f"news:{source_name}" if source_name else "news",
                    author=source_name,
                    lang=self.lang,
                    region=self.region,
                )
            )

        self.log(f"collected {len(items)} items")
        return items

    @staticmethod
    def _entry_date(entry) -> datetime | None:
        raw = getattr(entry, "published", None) or getattr(entry, "updated", None)
        if not raw:
            return None
        try:
            dt = date_parser.parse(raw)
        except (ValueError, OverflowError):
            return None
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt

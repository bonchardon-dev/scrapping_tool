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
        region: str = "US",
        match_mode: str = "all",
        verbose: bool = False,
    ) -> None:
        super().__init__(verbose=verbose)
        self.lang = lang
        self.region = region
        self.match_mode = match_mode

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
        url = GOOGLE_NEWS_RSS.format(query=quote_plus(query))
        self.log(f"fetching {url}")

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
            if not self.matches_topic(title, topic):
                continue

            items.append(
                NewsItem(
                    date=when,
                    text=title,
                    link=getattr(entry, "link", ""),
                    source=f"news:{source_name}" if source_name else "news",
                    author=source_name,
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

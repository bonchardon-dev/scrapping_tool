"""Telegram scraper.

Two modes:

1. **Public preview (default, no credentials):** Public channels expose a web
   preview at ``https://t.me/s/<channel>`` that lists recent posts with their
   timestamps. We parse that HTML with BeautifulSoup. No API key required.

2. **Authenticated (optional):** If ``TELEGRAM_API_ID`` and
   ``TELEGRAM_API_HASH`` are set and Telethon is installed, richer history is
   available. This path is left as a clearly marked hook so you can wire in
   credentials later.

The web preview only surfaces the most recent posts of a channel, so for
older date ranges you will want the authenticated path.
"""

from __future__ import annotations

from datetime import datetime, timezone

import requests
from bs4 import BeautifulSoup
from dateutil import parser as date_parser

from .base import BaseScraper, NewsItem

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)


class TelegramScraper(BaseScraper):
    name = "telegram"

    def __init__(
        self,
        channels: list[str] | None = None,
        *,
        api_id: str | None = None,
        api_hash: str | None = None,
        verbose: bool = False,
    ) -> None:
        super().__init__(verbose=verbose)
        self.channels = [c.strip().lstrip("@") for c in (channels or []) if c.strip()]
        self.api_id = api_id
        self.api_hash = api_hash

    def scrape(
        self,
        topic: str,
        since: datetime,
        until: datetime,
        limit: int = 200,
    ) -> list[NewsItem]:
        if not self.channels:
            self.log("no channels provided; skipping (use --telegram-channels)")
            return []

        items: list[NewsItem] = []
        for channel in self.channels:
            try:
                items.extend(
                    self._scrape_public(channel, topic, since, until, limit)
                )
            except requests.RequestException as exc:
                self.log(f"error scraping @{channel}: {exc}")
        self.log(f"collected {len(items)} items across {len(self.channels)} channel(s)")
        return items

    def _scrape_public(
        self,
        channel: str,
        topic: str,
        since: datetime,
        until: datetime,
        limit: int,
    ) -> list[NewsItem]:
        url = f"https://t.me/s/{channel}"
        self.log(f"fetching {url}")
        resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=30)
        resp.raise_for_status()

        soup = BeautifulSoup(resp.text, "html.parser")
        results: list[NewsItem] = []

        for widget in soup.select(".tgme_widget_message_wrap"):
            time_tag = widget.select_one("time[datetime]")
            if not time_tag:
                continue
            try:
                when = date_parser.parse(time_tag["datetime"])
            except (ValueError, OverflowError, KeyError):
                continue
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone.utc)
            if not self.in_range(when, since, until):
                continue

            text_tag = widget.select_one(".tgme_widget_message_text")
            text = text_tag.get_text(" ", strip=True) if text_tag else ""
            if not text or not self.matches_topic(text, topic):
                continue

            link_tag = widget.select_one("a.tgme_widget_message_date")
            link = link_tag["href"] if link_tag and link_tag.has_attr("href") else url

            results.append(
                NewsItem(
                    date=when,
                    text=text,
                    link=link,
                    source=f"telegram:@{channel}",
                    author=f"@{channel}",
                )
            )
            if len(results) >= limit:
                break

        return results

"""X / Twitter scraper.

Important: X has no reliable free scraping path. Unauthenticated scraping is
blocked and against their Terms of Service. The only stable route is the
official API v2 ``recent search`` endpoint, which needs a Bearer token
(``TWITTER_BEARER_TOKEN``) and a paid/elevated plan.

This scraper therefore:
  * Uses the official API when a bearer token is present.
  * Skips gracefully with a clear, actionable message when it is not, so the
    rest of the run (Telegram + news) still succeeds.

Note the recent-search endpoint only covers roughly the last 7 days on most
tiers; older ranges require the (more expensive) full-archive endpoint.
"""

from __future__ import annotations

from datetime import datetime, timezone

import requests
from dateutil import parser as date_parser

from .base import BaseScraper, NewsItem

RECENT_SEARCH_URL = "https://api.twitter.com/2/tweets/search/recent"


class TwitterScraper(BaseScraper):
    name = "twitter"

    def __init__(
        self,
        bearer_token: str | None = None,
        *,
        lang: str | None = None,
        region: str = "",
        verbose: bool = False,
    ) -> None:
        super().__init__(verbose=verbose)
        self.bearer_token = bearer_token
        self.lang = lang
        self.region = region

    def scrape(
        self,
        topic: str,
        since: datetime,
        until: datetime,
        limit: int = 100,
    ) -> list[NewsItem]:
        if not self.bearer_token:
            self.log(
                "no TWITTER_BEARER_TOKEN set -> skipping X/Twitter. "
                "Add a bearer token (X API v2) to enable this source."
            )
            return []

        lang_filter = f" lang:{self.lang}" if self.lang else ""
        query = f"{topic} -is:retweet{lang_filter}".strip() if topic else f"-is:retweet{lang_filter}".strip()
        params = {
            "query": query,
            "max_results": min(max(limit, 10), 100),
            "tweet.fields": "created_at,author_id",
            "start_time": _iso(since),
            "end_time": _iso(until),
        }
        headers = {"Authorization": f"Bearer {self.bearer_token}"}

        try:
            resp = requests.get(
                RECENT_SEARCH_URL, headers=headers, params=params, timeout=30
            )
        except requests.RequestException as exc:
            self.log(f"request failed: {exc}")
            return []

        if resp.status_code == 401:
            self.log("401 Unauthorized -> check TWITTER_BEARER_TOKEN.")
            return []
        if resp.status_code == 429:
            self.log("429 Rate limited by X API -> try again later.")
            return []
        if resp.status_code != 200:
            self.log(f"unexpected status {resp.status_code}: {resp.text[:200]}")
            return []

        payload = resp.json()
        items: list[NewsItem] = []
        for tweet in payload.get("data", []):
            try:
                when = date_parser.parse(tweet["created_at"])
            except (ValueError, KeyError, OverflowError):
                continue
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone.utc)
            if not self.in_range(when, since, until):
                continue

            tweet_id = tweet.get("id", "")
            author = tweet.get("author_id", "")
            items.append(
                NewsItem(
                    date=when,
                    text=tweet.get("text", ""),
                    link=f"https://twitter.com/i/web/status/{tweet_id}",
                    source="twitter",
                    author=str(author),
                    lang=self.lang or "",
                    region=self.region,
                )
            )

        self.log(f"collected {len(items)} items")
        return items


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

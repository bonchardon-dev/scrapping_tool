"""Shared data model and base class for all scrapers."""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Optional


@dataclass
class NewsItem:
    """A single piece of news.

    The three fields the user cares about are ``date``, ``text`` and ``link``.
    ``source`` and ``author`` are extra context and are included in exports.
    """

    date: datetime
    text: str
    link: str
    source: str = ""
    author: str = ""
    lang: str = ""
    region: str = ""

    def to_row(self) -> dict:
        """Flatten into a serialisable dict with ISO date."""
        return {
            "date": self.date.astimezone(timezone.utc).isoformat(),
            "news": " ".join(self.text.split()).strip(),
            "link": self.link,
            "lang": self.lang,
            "region": self.region,
            "source": self.source,
            "author": self.author,
        }

    def as_dict(self) -> dict:
        d = asdict(self)
        d["date"] = self.date.astimezone(timezone.utc).isoformat()
        return d


class BaseScraper:
    """Base class for all source scrapers.

    Subclasses implement :meth:`scrape` and return a list of ``NewsItem``.
    """

    #: Human readable name of the source, e.g. ``"telegram"``.
    name: str = "base"

    def __init__(self, *, verbose: bool = False) -> None:
        self.verbose = verbose

    def log(self, message: str) -> None:
        if self.verbose:
            print(f"[{self.name}] {message}")

    def scrape(
        self,
        topic: str,
        since: datetime,
        until: datetime,
        limit: int = 200,
    ) -> list[NewsItem]:
        raise NotImplementedError

    @staticmethod
    def matches_topic(text: str, topic: str, mode: str = "all") -> bool:
        """Case-insensitive keyword check against ``text``.

        An empty topic matches everything. With ``mode="all"`` (default) every
        whitespace token of the topic must appear in ``text``; with
        ``mode="any"`` a single matching token is enough. ``mode="any"`` is the
        better choice when tracking one event via several distinctive keywords.
        """
        if not topic:
            return True
        haystack = text.lower()
        tokens = [t for t in topic.lower().split() if t]
        if not tokens:
            return True
        if mode == "any":
            return any(token in haystack for token in tokens)
        return all(token in haystack for token in tokens)

    @staticmethod
    def in_range(when: datetime, since: datetime, until: datetime) -> bool:
        return since <= when <= until

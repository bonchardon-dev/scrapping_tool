"""News scraper CLI.

Scrape news about a topic over a time window from Telegram, general news and
X/Twitter, and save the results to a file with columns: date, news, link.

Examples
--------
Scrape the last 7 days of general news about "elections":

    python main.py --topic "elections" --days 7

Scrape Telegram channels + news for a fixed date range into JSON:

    python main.py --topic "AI" \
        --since 2026-07-01 --until 2026-07-20 \
        --sources telegram,news \
        --telegram-channels durov,telegram \
        --output ai_news.json --format json

Credentials (optional) are read from environment variables:
    TELEGRAM_API_ID, TELEGRAM_API_HASH   (authenticated Telegram)
    TWITTER_BEARER_TOKEN                 (X / Twitter API v2)
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timedelta, timezone

from dateutil import parser as date_parser

from output import write_output
from scrapers import GoogleNewsScraper, TelegramScraper, TwitterScraper
from scrapers.base import NewsItem

VALID_SOURCES = {"telegram", "news", "twitter"}


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="news-scraper",
        description="Scrape news on a topic over a time period from "
        "Telegram, general news and X/Twitter.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--topic", "-t", default="", help="Topic / keywords to search for.")

    when = p.add_argument_group("time window")
    when.add_argument("--days", type=int, help="Look back this many days from now.")
    when.add_argument("--since", help="Start date (YYYY-MM-DD or ISO datetime).")
    when.add_argument("--until", help="End date (YYYY-MM-DD or ISO datetime).")

    p.add_argument(
        "--sources",
        default="news,telegram,twitter",
        help="Comma-separated sources: news, telegram, twitter. "
        "Default: news,telegram,twitter",
    )
    p.add_argument(
        "--telegram-channels",
        default="",
        help="Comma-separated public Telegram channel usernames (no @).",
    )
    p.add_argument(
        "--limit",
        type=int,
        default=200,
        help="Max items per source (default 200).",
    )

    out = p.add_argument_group("output")
    out.add_argument("--output", "-o", default="news.csv", help="Output file path.")
    out.add_argument(
        "--format",
        "-f",
        choices=["csv", "json"],
        default="csv",
        help="Output format (default csv).",
    )
    out.add_argument(
        "--core-only",
        action="store_true",
        help="Only write date, news, link columns (omit source/author).",
    )

    p.add_argument("--verbose", "-v", action="store_true", help="Verbose logging.")
    return p.parse_args(argv)


def resolve_window(args: argparse.Namespace) -> tuple[datetime, datetime]:
    """Determine the [since, until] window from the CLI args."""
    now = datetime.now(timezone.utc)

    until = _parse_dt(args.until, default=now, end_of_day=True)
    if args.since:
        since = _parse_dt(args.since, default=now)
    elif args.days is not None:
        since = until - timedelta(days=args.days)
    else:
        since = until - timedelta(days=7)  # sensible default

    if since > until:
        raise SystemExit("Error: --since is after --until.")
    return since, until


def _parse_dt(value: str | None, *, default: datetime, end_of_day: bool = False) -> datetime:
    if not value:
        return default
    dt = date_parser.parse(value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    # If a bare date was given for --until, extend to end of that day.
    if end_of_day and dt.hour == 0 and dt.minute == 0 and dt.second == 0:
        dt = dt.replace(hour=23, minute=59, second=59)
    return dt


def build_scrapers(args: argparse.Namespace, requested: set[str]) -> list:
    scrapers = []
    if "news" in requested:
        scrapers.append(GoogleNewsScraper(verbose=args.verbose))
    if "telegram" in requested:
        channels = [c for c in args.telegram_channels.split(",") if c.strip()]
        scrapers.append(
            TelegramScraper(
                channels=channels,
                api_id=os.getenv("TELEGRAM_API_ID"),
                api_hash=os.getenv("TELEGRAM_API_HASH"),
                verbose=args.verbose,
            )
        )
    if "twitter" in requested:
        scrapers.append(
            TwitterScraper(
                bearer_token=os.getenv("TWITTER_BEARER_TOKEN"),
                verbose=args.verbose,
            )
        )
    return scrapers


def dedupe(items: list[NewsItem]) -> list[NewsItem]:
    seen: set[str] = set()
    unique: list[NewsItem] = []
    for item in items:
        key = item.link or f"{item.date.isoformat()}::{item.text[:80]}"
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)
    return unique


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    requested = {s.strip().lower() for s in args.sources.split(",") if s.strip()}
    invalid = requested - VALID_SOURCES
    if invalid:
        raise SystemExit(
            f"Error: unknown source(s): {', '.join(sorted(invalid))}. "
            f"Valid: {', '.join(sorted(VALID_SOURCES))}"
        )

    since, until = resolve_window(args)

    print(
        f"Scraping topic={args.topic!r} "
        f"from {since.date()} to {until.date()} "
        f"across: {', '.join(sorted(requested))}"
    )

    all_items: list[NewsItem] = []
    for scraper in build_scrapers(args, requested):
        try:
            items = scraper.scrape(args.topic, since, until, limit=args.limit)
            print(f"  - {scraper.name}: {len(items)} item(s)")
            all_items.extend(items)
        except Exception as exc:  # keep one bad source from killing the run
            print(f"  - {scraper.name}: FAILED ({exc})", file=sys.stderr)

    all_items = dedupe(all_items)
    all_items.sort(key=lambda i: i.date, reverse=True)

    write_output(
        all_items,
        args.output,
        fmt=args.format,
        include_meta=not args.core_only,
    )

    print(f"\nDone. Wrote {len(all_items)} item(s) to {args.output}")
    if not all_items:
        print(
            "No items found. Tips: widen the date range (--days), simplify the "
            "--topic, or add --telegram-channels / API credentials.",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

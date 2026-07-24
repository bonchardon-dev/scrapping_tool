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
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dateutil import parser as date_parser

from languages import DEFAULT_LANGUAGES, resolve_editions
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

    ml = p.add_argument_group("multi-language tracking")
    ml.add_argument(
        "--languages",
        "-l",
        default="",
        help="Comma-separated language codes to track the story in, broken "
        "down by region (e.g. en,ru,pl,fr,ja). Use 'all' for the default set. "
        "Enables multi-language mode.",
    )
    ml.add_argument(
        "--story",
        help="Path to a story JSON file with per-language search queries "
        "(see stories/*.json). Used to translate the query per language.",
    )
    ml.add_argument(
        "--match-mode",
        choices=["all", "any"],
        default="all",
        help="Title keyword filter: 'all' tokens must match (default) or "
        "'any' single token is enough.",
    )

    out = p.add_argument_group("output")
    out.add_argument("--output", "-o", default="news.csv", help="Output file path.")
    out.add_argument(
        "--format",
        "-f",
        choices=["csv", "json", "html", "docx", "pdf"],
        default="csv",
        help="Output format: csv, json, html, docx (Word), or pdf. "
        "html/docx/pdf are readable reports for non-programmers. Default csv.",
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


def load_story(path: str | None) -> dict[str, dict]:
    """Load per-language queries from a story JSON file.

    Returns a mapping ``lang -> {"query": ..., "match": ...}``. Returns an
    empty dict when no path is given.
    """
    if not path:
        return {}
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    langs = data.get("languages", {})
    if not isinstance(langs, dict):
        raise SystemExit(f"Error: story file {path} has no 'languages' object.")
    return langs


def query_for_lang(lang: str, story: dict[str, dict], fallback: str) -> tuple[str, str]:
    """Resolve the (query, match) pair for a language.

    Falls back to the CLI --topic when the story has no entry for that language.
    """
    entry = story.get(lang)
    if entry and entry.get("query"):
        return entry["query"], entry.get("match", "")
    return fallback, ""


def collect_multilang(
    args: argparse.Namespace,
    requested: set[str],
    since: datetime,
    until: datetime,
    story: dict[str, dict],
) -> list[NewsItem]:
    """Run the requested sources across every requested language/region."""
    languages = (
        DEFAULT_LANGUAGES
        if args.languages.strip().lower() == "all"
        else [c for c in args.languages.split(",") if c.strip()]
    )
    editions = resolve_editions(languages)

    all_items: list[NewsItem] = []

    # News: one query per regional edition.
    if "news" in requested:
        for ed in editions:
            query, match = query_for_lang(ed.lang, story, args.topic)
            scraper = GoogleNewsScraper(
                lang=ed.lang,
                region=ed.region,
                hl=ed.hl,
                gl=ed.gl,
                ceid=ed.ceid,
                match_mode="any" if match else args.match_mode,
                match_terms=match,
                verbose=args.verbose,
            )
            try:
                items = scraper.scrape(query, since, until, limit=args.limit)
                print(f"  - news [{ed.lang}/{ed.region}]: {len(items)} item(s)")
                all_items.extend(items)
            except Exception as exc:
                print(
                    f"  - news [{ed.lang}/{ed.region}]: FAILED ({exc})",
                    file=sys.stderr,
                )

    # Twitter: one query per language (region-agnostic on the API).
    if "twitter" in requested:
        seen_langs: set[str] = set()
        for ed in editions:
            if ed.lang in seen_langs:
                continue
            seen_langs.add(ed.lang)
            query, _ = query_for_lang(ed.lang, story, args.topic)
            scraper = TwitterScraper(
                bearer_token=os.getenv("TWITTER_BEARER_TOKEN"),
                lang=ed.lang,
                region="",
                verbose=args.verbose,
            )
            try:
                items = scraper.scrape(query, since, until, limit=args.limit)
                print(f"  - twitter [{ed.lang}]: {len(items)} item(s)")
                all_items.extend(items)
            except Exception as exc:
                print(f"  - twitter [{ed.lang}]: FAILED ({exc})", file=sys.stderr)

    # Telegram: channels are language-agnostic; match against all story
    # keywords/queries at once using ANY mode so any language can hit.
    if "telegram" in requested:
        channels = [c for c in args.telegram_channels.split(",") if c.strip()]
        combined = " ".join(
            [args.topic]
            + [e.get("query", "") for e in story.values()]
            + [e.get("match", "") for e in story.values()]
        ).strip()
        scraper = TelegramScraper(
            channels=channels,
            api_id=os.getenv("TELEGRAM_API_ID"),
            api_hash=os.getenv("TELEGRAM_API_HASH"),
            verbose=args.verbose,
        )
        try:
            # Use ANY-match so a post in any language can match.
            items = _scrape_telegram_any(scraper, combined, since, until, args.limit)
            print(f"  - telegram [multi]: {len(items)} item(s)")
            all_items.extend(items)
        except Exception as exc:
            print(f"  - telegram [multi]: FAILED ({exc})", file=sys.stderr)

    return all_items


def _scrape_telegram_any(
    scraper: TelegramScraper,
    combined_query: str,
    since: datetime,
    until: datetime,
    limit: int,
) -> list[NewsItem]:
    """Telegram scrape using ANY-token matching via monkeypatched matcher."""
    original = scraper.matches_topic
    scraper.matches_topic = (  # type: ignore[assignment]
        lambda text, topic, mode="any": original(text, topic, mode="any")
    )
    try:
        return scraper.scrape(combined_query, since, until, limit=limit)
    finally:
        scraper.matches_topic = original  # type: ignore[assignment]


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

    multilang = bool(args.languages.strip())
    story = load_story(args.story)

    if multilang:
        langs = (
            "all -> " + ",".join(DEFAULT_LANGUAGES)
            if args.languages.strip().lower() == "all"
            else args.languages
        )
        print(
            f"Tracking story from {since.date()} to {until.date()} "
            f"across sources: {', '.join(sorted(requested))} | "
            f"languages: {langs}"
            + (f" | story: {args.story}" if args.story else "")
        )
        all_items = collect_multilang(args, requested, since, until, story)
    else:
        print(
            f"Scraping topic={args.topic!r} "
            f"from {since.date()} to {until.date()} "
            f"across: {', '.join(sorted(requested))}"
        )
        all_items = []
        for scraper in build_scrapers(args, requested):
            try:
                items = scraper.scrape(args.topic, since, until, limit=args.limit)
                print(f"  - {scraper.name}: {len(items)} item(s)")
                all_items.extend(items)
            except Exception as exc:  # keep one bad source from killing the run
                print(f"  - {scraper.name}: FAILED ({exc})", file=sys.stderr)

    all_items = dedupe(all_items)
    all_items.sort(key=lambda i: i.date, reverse=True)

    report_topic = args.topic or (Path(args.story).stem if args.story else "")
    write_output(
        all_items,
        args.output,
        fmt=args.format,
        include_meta=not args.core_only,
        topic=report_topic,
    )

    if multilang and all_items:
        print("\nBreakdown by language / region:")
        counts: dict[tuple[str, str], int] = {}
        for it in all_items:
            key = (it.lang or "?", it.region or "-")
            counts[key] = counts.get(key, 0) + 1
        for (lang, region), n in sorted(counts.items()):
            print(f"  {lang:>3} | {region:<16} {n}")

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

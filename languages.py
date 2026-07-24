"""Language + region editions for multi-language news tracking.

Google News is available in many language/region editions. Each edition is
selected with three parameters:

* ``hl``   - interface language (e.g. ``en-US``, ``ru``, ``ja``)
* ``gl``   - geographic region  (e.g. ``US``, ``RU``, ``JP``)
* ``ceid`` - the combined edition id (e.g. ``US:en``)

Tracking a single story "in all languages, broken down by region" means
querying each of these editions with a query translated into that language,
then tagging every result with the language and region it came from.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Edition:
    """A single Google News language/region edition."""

    lang: str  # short language code: en, ru, pl, fr, ja, uk
    region: str  # human-readable region label: "United States", "France", ...
    hl: str  # interface language param
    gl: str  # geographic region param
    ceid: str  # combined edition id


# One language can map to several regional editions (e.g. English -> US + UK).
EDITIONS: dict[str, list[Edition]] = {
    "uk": [
        Edition("uk", "Ukraine", "uk", "UA", "UA:uk"),
    ],
    "en": [
        Edition("en", "United States", "en-US", "US", "US:en"),
        Edition("en", "United Kingdom", "en-GB", "GB", "GB:en"),
    ],
    "ru": [
        Edition("ru", "Russia", "ru", "RU", "RU:ru"),
    ],
    "pl": [
        Edition("pl", "Poland", "pl", "PL", "PL:pl"),
    ],
    "fr": [
        Edition("fr", "France", "fr", "FR", "FR:fr"),
        Edition("fr", "Canada (FR)", "fr", "CA", "CA:fr"),
    ],
    "ja": [
        Edition("ja", "Japan", "ja", "JP", "JP:ja"),
    ],
    "zh": [
        Edition("zh", "China", "zh-CN", "CN", "CN:zh-Hans"),
        Edition("zh", "Taiwan", "zh-TW", "TW", "TW:zh-Hant"),
        Edition("zh", "Hong Kong", "zh-HK", "HK", "HK:zh-Hant"),
    ],
}

# Sensible default set when the user asks for "all languages".
DEFAULT_LANGUAGES = ["uk", "en", "ru", "pl", "fr", "ja", "zh"]


def resolve_editions(languages: list[str]) -> list[Edition]:
    """Expand a list of language codes into concrete regional editions.

    Unknown language codes are turned into a best-effort edition so the tool
    still runs (``hl``/``gl`` derived from the code itself).
    """
    editions: list[Edition] = []
    for code in languages:
        code = code.strip().lower()
        if not code:
            continue
        if code in EDITIONS:
            editions.extend(EDITIONS[code])
        else:
            gl = code.upper()
            editions.append(Edition(code, gl, code, gl, f"{gl}:{code}"))
    return editions

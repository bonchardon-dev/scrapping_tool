"""News scraping package.

Exposes the individual source scrapers and the shared data model.
"""

from .base import NewsItem, BaseScraper
from .news import GoogleNewsScraper
from .telegram import TelegramScraper
from .twitter import TwitterScraper

__all__ = [
    "NewsItem",
    "BaseScraper",
    "GoogleNewsScraper",
    "TelegramScraper",
    "TwitterScraper",
]

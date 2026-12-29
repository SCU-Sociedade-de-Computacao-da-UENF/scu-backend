"""In-memory content, replaced as a whole whenever the repository changes."""

import asyncio
import logging
import time
import unicodedata
from collections import Counter
from datetime import UTC, date, datetime

from app.content.models import (
    Category,
    CategoryInfo,
    ContentCard,
    ContentDetail,
    ContentPage,
    ContentStatus,
    TagInfo,
)
from app.content.parser import ContentItem, ParsedContent, parse_content
from app.content.sources import ContentSource, SourceError

logger = logging.getLogger(__name__)

MAX_RELATED = 3
# Retry sooner than usual while there is nothing to serve.
EMPTY_RETRY_SECONDS = 10


def normalize(text: str) -> str:
    """Lowercase and strip accents, so "computacao" finds "Computação"."""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(char for char in decomposed if not unicodedata.combining(char))


class Snapshot:
    """Immutable view of one version of the content."""

    def __init__(self, version: str, content: ParsedContent) -> None:
        self.version = version
        self._loaded_at = datetime.now(UTC)
        self._categories = content.categories
        self._issues = content.issues
        # Newest first; undated items (alumni) come last, by name.
        self._items = sorted(
            content.items,
            key=lambda item: (
                -(item.card.date or date.min).toordinal(),
                normalize(item.card.title),
            ),
        )
        self._by_key = {(item.card.category, item.card.slug): item for item in self._items}
        self._search_texts = {
            key: normalize(item.search_text) for key, item in self._by_key.items()
        }

    @property
    def status(self) -> ContentStatus:
        return ContentStatus(
            version=self.version,
            loaded_at=self._loaded_at,
            total=len(self._items),
            issues=self._issues,
        )

    @property
    def categories(self) -> list[CategoryInfo]:
        totals = Counter(item.card.category for item in self._items)
        return [
            CategoryInfo(
                category=category,
                title=metadata.title,
                description=metadata.description,
                total=totals[category],
            )
            for category, metadata in self._categories.items()
        ]

    @property
    def tags(self) -> list[TagInfo]:
        totals = Counter(tag for item in self._items for tag in item.card.tags)
        ordered = sorted(totals.items(), key=lambda entry: (-entry[1], entry[0]))
        return [TagInfo(tag=tag, total=total) for tag, total in ordered]

    def search(
        self,
        *,
        category: Category | None = None,
        tag: str | None = None,
        query: str | None = None,
        page: int = 1,
        page_size: int = 12,
    ) -> ContentPage:
        terms = normalize(query or "").split()

        def matches(item: ContentItem) -> bool:
            card = item.card
            text = self._search_texts[card.category, card.slug]
            return (
                (category is None or card.category == category)
                and (tag is None or tag in card.tags)
                and all(term in text for term in terms)
            )

        cards = [item.card for item in self._items if matches(item)]
        start = (page - 1) * page_size
        return ContentPage(
            items=cards[start : start + page_size],
            total=len(cards),
            page=page,
            page_size=page_size,
        )

    def get(self, category: Category, slug: str) -> ContentDetail | None:
        item = self._by_key.get((category, slug))
        if item is None:
            return None
        return ContentDetail(
            **dict(item.card),
            html=item.html,
            table_of_contents=item.headings,
            related=self._related(item),
        )

    def _related(self, item: ContentItem) -> list[ContentCard]:
        tags = set(item.card.tags)
        shared = [(len(tags & set(other.card.tags)), other.card) for other in self._items]
        candidates = [entry for entry in shared if entry[0] and entry[1] is not item.card]
        candidates.sort(key=lambda entry: -entry[0])
        return [card for _, card in candidates[:MAX_RELATED]]


class ContentStore:
    def __init__(
        self, source: ContentSource, asset_url_template: str, refresh_seconds: int
    ) -> None:
        self._source = source
        self._asset_url_template = asset_url_template
        self._refresh_seconds = refresh_seconds
        self._lock = asyncio.Lock()
        self._next_check = 0.0
        self.snapshot: Snapshot | None = None

    async def refresh(self) -> Snapshot:
        """Load the latest version. On failure, the current snapshot stays in place."""
        async with self._lock:
            return await self._refresh()

    async def get_snapshot(self) -> Snapshot | None:
        """Return the current content, checking for a new version when it is due.

        The check happens during a request, not in a background loop, because serverless
        platforms such as Cloud Run suspend the CPU between requests.
        """
        if time.monotonic() < self._next_check:
            return self.snapshot
        if self.snapshot and self._lock.locked():
            return self.snapshot  # Someone else is already refreshing.
        async with self._lock:
            if time.monotonic() >= self._next_check:
                try:
                    await self._refresh()
                except SourceError as error:
                    logger.warning("Content refresh failed: %s", error)
                except Exception:  # A bad update must never take the current content down.
                    logger.exception("Unexpected error while refreshing content")
        return self.snapshot

    async def _refresh(self) -> Snapshot:
        try:
            version = await self._source.get_version()
            if self.snapshot is None or self.snapshot.version != version:
                files = await self._source.fetch(version)
                asset_base_url = self._asset_url_template.replace("{sha}", version)
                content = await asyncio.to_thread(parse_content, files, asset_base_url)
                self.snapshot = Snapshot(version, content)
                logger.info("Loaded %d items from %s", len(content.items), version)
                for issue in content.issues:
                    logger.warning("Skipped %s: %s", issue.path, issue.message)
            return self.snapshot
        finally:
            delay = self._refresh_seconds
            if self.snapshot is None:
                delay = min(delay, EMPTY_RETRY_SECONDS)
            self._next_check = time.monotonic() + delay

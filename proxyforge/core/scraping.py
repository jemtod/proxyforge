"""Jalankan beberapa sumber secara concurrent dan isolasikan error sumber."""

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field

from proxyforge.core.concurrency import run_pool
from proxyforge.core.models import Proxy
from proxyforge.scrapers.base import BaseScraper, ScraperError


@dataclass(slots=True)
class SourceResult:
    name: str
    proxies: list[Proxy] = field(default_factory=list)
    error: str | None = None


async def scrape_sources(
    scrapers: Sequence[BaseScraper], *, workers: int,
    on_start: Callable[[int, BaseScraper], Awaitable[None]] | None = None,
    on_result: Callable[[int, SourceResult], Awaitable[None]] | None = None,
) -> list[SourceResult]:
    async def fetch(scraper: BaseScraper) -> SourceResult:
        try:
            return SourceResult(scraper.name, await scraper.fetch())
        except ScraperError as exc:
            return SourceResult(scraper.name, error=str(exc))

    return await run_pool(scrapers, fetch, workers=workers,
                          on_start=on_start, on_result=on_result)

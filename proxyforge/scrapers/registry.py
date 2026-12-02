"""Pemetaan ID konfigurasi ke implementasi scraper."""

import httpx

from proxyforge.config import Config
from proxyforge.scrapers.base import BaseScraper
from proxyforge.scrapers.source_a import GeonodeScraper
from proxyforge.scrapers.source_b import FreeProxyListScraper
from proxyforge.scrapers.text_sources import (
    FusionProxiesScraper, MaximilianFeixScraper, MonosansScraper,
    ProxiflyScraper, ProxmintScraper, ProxyScrapeScraper,
    TheSpeedXScraper, VakhovScraper,
)

SCRAPERS: dict[str, type[BaseScraper]] = {
    GeonodeScraper.source_id: GeonodeScraper,
    FreeProxyListScraper.source_id: FreeProxyListScraper,
    TheSpeedXScraper.source_id: TheSpeedXScraper,
    MonosansScraper.source_id: MonosansScraper,
    ProxiflyScraper.source_id: ProxiflyScraper,
    VakhovScraper.source_id: VakhovScraper,
    MaximilianFeixScraper.source_id: MaximilianFeixScraper,
    ProxyScrapeScraper.source_id: ProxyScrapeScraper,
    ProxmintScraper.source_id: ProxmintScraper,
    FusionProxiesScraper.source_id: FusionProxiesScraper,
}


def get_scrapers(config: Config, client: httpx.AsyncClient) -> list[BaseScraper]:
    unknown = set(config.active_sources) - SCRAPERS.keys()
    if unknown:
        raise ValueError(f"Sumber tidak dikenal: {', '.join(sorted(unknown))}")
    return [SCRAPERS[name](client, timeout=config.timeout)
            for name in config.active_sources]

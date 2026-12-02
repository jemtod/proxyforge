"""Sumber tambahan memakai respons tiruan; tidak perlu GitHub saat pytest."""

import asyncio

import httpx
import pytest

from proxyforge.config import Config, DEFAULT_SOURCES
from proxyforge.core.models import Protocol, Status
from proxyforge.scrapers.base import ScraperError
from proxyforge.scrapers.registry import get_scrapers, SCRAPERS
from proxyforge.scrapers.text_sources import (
    FusionProxiesScraper, MaximilianFeixScraper, MonosansScraper,
    ProxiflyScraper, ProxmintScraper, ProxyScrapeScraper,
    TheSpeedXScraper, VakhovScraper,
)

SOURCES = [
    TheSpeedXScraper, MonosansScraper, ProxiflyScraper, VakhovScraper,
    MaximilianFeixScraper, ProxyScrapeScraper, ProxmintScraper,
    FusionProxiesScraper,
]
MIXED_PROTOCOL_SOURCES = [
    MonosansScraper, ProxiflyScraper, MaximilianFeixScraper,
    ProxyScrapeScraper, ProxmintScraper, FusionProxiesScraper,
]


def fetch(cls, text="", status=200, error=None):
    async def run():
        def handler(request):
            assert str(request.url) == cls.url
            if error:
                raise error("gangguan tiruan", request=request)
            return httpx.Response(status, text=text)
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            proxies = await cls(client).fetch()
            assert not client.is_closed
            return proxies
    return asyncio.run(run())


@pytest.mark.parametrize("cls", [TheSpeedXScraper, VakhovScraper])
def test_bare_http_lists(cls):
    proxies = fetch(cls, "\ufeff192.0.2.1:8080\r\n192.0.2.1:8080\r\n# komentar\ninvalid\n[2001:db8::1]:80\n")
    assert len(proxies) == 2
    assert all(p.protocol is Protocol.HTTP for p in proxies)
    assert all(p.source == cls.source_id and p.status is Status.UNCHECKED for p in proxies)


@pytest.mark.parametrize("cls", MIXED_PROTOCOL_SOURCES)
def test_mixed_protocols_and_invalid_records(cls):
    text = "\n".join([
        "http://192.0.2.1:80", "https://192.0.2.1:80", "socks4://192.0.2.2:1080",
        "socks5://[2001:db8::1]:1080", "http://192.0.2.1:80", "192.0.2.3:80",
        "socks5://user:pass@192.0.2.4:80", "ftp://192.0.2.4:80", "http://192.0.2.4:70000",
    ])
    proxies = fetch(cls, text)
    assert len(proxies) == 4
    assert [p.protocol for p in proxies] == list(Protocol)
    assert all(p.source == cls.source_id for p in proxies)
    assert all(p.source_ids == (cls.source_id,) for p in proxies)


def test_added_source_ids_and_urls_are_unique():
    added = SOURCES[4:]
    assert [source.source_id for source in added] == [
        "maximilianfeix", "proxyscrape", "proxmint", "fusionproxies",
    ]
    assert len({source.url for source in added}) == len(added)
    assert all(source.url.startswith("https://") for source in added)


@pytest.mark.parametrize("cls", SOURCES)
@pytest.mark.parametrize("text", ["<html>Access denied</html>", "not a proxy list"])
def test_invalid_content_is_not_silent_empty_success(cls, text):
    with pytest.raises(ScraperError, match="format sumber tidak valid"):
        fetch(cls, text)


@pytest.mark.parametrize("cls", SOURCES)
def test_empty_is_valid(cls):
    assert fetch(cls, "# belum ada proxy\n\n") == []


@pytest.mark.parametrize("cls", SOURCES)
@pytest.mark.parametrize("status", [403, 404, 429, 500])
def test_failed_http(cls, status):
    with pytest.raises(ScraperError, match=cls.name.replace(" (HTTP)", "")):
        fetch(cls, status=status)


@pytest.mark.parametrize("cls", SOURCES)
def test_timeout(cls):
    with pytest.raises(ScraperError):
        fetch(cls, error=httpx.ReadTimeout)


def test_all_default_sources_are_registered():
    async def run():
        async with httpx.AsyncClient() as client:
            scrapers = get_scrapers(Config(), client)
            assert [s.source_id for s in scrapers] == list(DEFAULT_SOURCES)
    asyncio.run(run())
    assert len(SCRAPERS) == 10

"""Seluruh respons jaringan di modul ini memakai MockTransport."""

import asyncio
from pathlib import Path

import httpx
import pytest

from proxyforge.config import DEFAULT_SOURCES, Config
from proxyforge.core.models import Protocol, Status
from proxyforge.scrapers.base import BaseScraper, ScraperError
from proxyforge.scrapers.registry import SCRAPERS, get_scrapers
from proxyforge.scrapers.source_a import GeonodeScraper
from proxyforge.scrapers.source_b import FreeProxyListScraper

FIXTURES = Path(__file__).parent / "fixtures"


def fetch(scraper_class, handler):
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            result = await scraper_class(client, timeout=2.5).fetch()
            assert not client.is_closed
            return result
    return asyncio.run(run())


def test_geonode_protocols_dedupe_and_invalid_rows():
    def handler(request):
        assert request.url.host == "proxylist.geonode.com"
        assert request.url.params["limit"] == "500"
        assert request.extensions["timeout"]["read"] == 2.5
        return httpx.Response(200, content=(FIXTURES / "geonode.json").read_bytes())
    proxies = fetch(GeonodeScraper, handler)
    assert [(p.endpoint, p.protocol) for p in proxies] == [
        ("192.0.2.1:8080", Protocol.HTTP), ("192.0.2.1:8080", Protocol.HTTPS),
        ("192.0.2.2:1080", Protocol.SOCKS4), ("192.0.2.2:1080", Protocol.SOCKS5),
    ]
    assert all(p.source == "source_a" and p.status == Status.UNCHECKED for p in proxies)


def test_html_current_table_and_invalid_rows():
    proxies = fetch(FreeProxyListScraper, lambda request: httpx.Response(
        200, content=(FIXTURES / "free_proxy_list.html").read_bytes()))
    assert [(p.endpoint, p.protocol) for p in proxies] == [
        ("192.0.2.10:8080", Protocol.HTTP), ("192.0.2.11:1080", Protocol.SOCKS5),
    ]
    assert all(p.source == "source_b" for p in proxies)


def test_html_split_address_and_reordered_headers():
    html = '''<table><tr><th>Protocol</th><th>IP : Port</th></tr>
    <tr><td>HTTPS</td><td>192.0.2.1<span>:443</span></td></tr>
    <tr><td>SOCKS4</td><td>[2001:db8::1]:1080</td></tr></table>'''
    proxies = fetch(FreeProxyListScraper, lambda r: httpx.Response(200, text=html))
    assert [p.url for p in proxies] == [
        "https://192.0.2.1:443", "socks4://[2001:db8::1]:1080",
    ]


def test_html_legacy_connect_is_http():
    html = '''<table><tr><th>IP Address</th><th>Port</th><th>Https</th></tr>
    <tr><td>192.0.2.1</td><td>3128</td><td>yes</td></tr></table>'''
    proxies = fetch(FreeProxyListScraper, lambda r: httpx.Response(200, text=html))
    assert proxies[0].protocol is Protocol.HTTP


@pytest.mark.parametrize("scraper_class", [GeonodeScraper, FreeProxyListScraper])
@pytest.mark.parametrize("status", [403, 429, 500])
def test_http_errors_are_source_errors(scraper_class, status):
    with pytest.raises(ScraperError, match=scraper_class.name):
        fetch(scraper_class, lambda r: httpx.Response(status))


@pytest.mark.parametrize("scraper_class", [GeonodeScraper, FreeProxyListScraper])
@pytest.mark.parametrize("error", [httpx.ConnectError, httpx.ReadTimeout])
def test_network_errors(scraper_class, error):
    def handler(request):
        raise error("gangguan tiruan", request=request)
    with pytest.raises(ScraperError, match="pengambilan sumber gagal"):
        fetch(scraper_class, handler)


@pytest.mark.parametrize("payload", ["bad-json", "[]", "{}", '{"data":{}}'])
def test_invalid_json_schema(payload):
    with pytest.raises(ScraperError, match="format sumber tidak valid"):
        fetch(GeonodeScraper, lambda r: httpx.Response(200, text=payload))


@pytest.mark.parametrize("html", ["<html>Blocked</html>", "<table></table>",
    "<table><tr><th>IP:Port</th></tr></table>"])
def test_missing_html_table_is_an_error(html):
    with pytest.raises(ScraperError, match="Tabel"):
        fetch(FreeProxyListScraper, lambda r: httpx.Response(200, text=html))


@pytest.mark.parametrize("scraper_class,body", [
    (GeonodeScraper, '{"data":[]}'),
    (FreeProxyListScraper, '<table><tr><th>IP:Port</th><th>Protocol</th></tr></table>'),
])
def test_valid_empty_source(scraper_class, body):
    assert fetch(scraper_class, lambda r: httpx.Response(200, text=body)) == []


def test_source_response_size_limit(monkeypatch):
    monkeypatch.setattr("proxyforge.scrapers.base.MAX_SOURCE_BYTES", 10)
    with pytest.raises(ScraperError, match="melebihi batas"):
        fetch(GeonodeScraper, lambda r: httpx.Response(200, content=b"x" * 11))


def test_redirect_is_followed():
    def handler(request):
        if request.url.path != "/next":
            return httpx.Response(302, headers={"Location": "/next"})
        return httpx.Response(200, json={"data": []})
    assert fetch(GeonodeScraper, handler) == []


def test_registry_active_sources_order_timeout_and_unknown():
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(
                lambda r: httpx.Response(200))) as client:
            scrapers = get_scrapers(Config(timeout=4, active_sources=["source_b", "source_a"]), client)
            assert [type(s) for s in scrapers] == [FreeProxyListScraper, GeonodeScraper]
            assert all(s.client is client and s.timeout == 4 for s in scrapers)
            assert get_scrapers(Config(active_sources=[]), client) == []
            with pytest.raises(ValueError, match="Sumber tidak dikenal: missing"):
                get_scrapers(Config(active_sources=["missing"]), client)
    asyncio.run(run())
    assert set(SCRAPERS) == set(DEFAULT_SOURCES)


def test_base_scraper_is_abstract():
    with pytest.raises(TypeError):
        BaseScraper(None)


def test_cancellation_is_not_converted_to_source_error():
    def handler(request):
        raise asyncio.CancelledError()
    with pytest.raises(asyncio.CancelledError):
        fetch(GeonodeScraper, handler)

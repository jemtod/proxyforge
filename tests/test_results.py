"""Filter/sort result semantics and combined source attribution."""

import asyncio

import pytest

from proxyforge.core.models import Protocol, Proxy, Status
from proxyforge.core.results import filter_and_sort_results, unique_endpoints
from proxyforge.core.scraping import scrape_sources


def test_filter_and_sort_results_keeps_missing_values_last():
    proxies = [
        Proxy("192.0.2.3", 80, Protocol.HTTP, status=Status.LIVE, response_time_ms=30),
        Proxy("192.0.2.1", 80, Protocol.SOCKS5, status=Status.DEAD, response_time_ms=10),
        Proxy("192.0.2.2", 80, status=Status.LIVE),
    ]
    assert [proxy.ip for proxy in filter_and_sort_results(
        proxies, protocol="http", status="live")] == ["192.0.2.3"]
    assert [proxy.ip for proxy in filter_and_sort_results(
        proxies, min_response_ms=20, max_response_ms=40,
        sort_by="response-time", descending=True)] == ["192.0.2.3"]
    assert [proxy.ip for proxy in filter_and_sort_results(
        proxies, sort_by="response-time")] == ["192.0.2.1", "192.0.2.3", "192.0.2.2"]
    assert [proxy.ip for proxy in filter_and_sort_results(
        proxies, sort_by="protocol")] == ["192.0.2.3", "192.0.2.1", "192.0.2.2"]
    address_order = [Proxy(address, 80) for address in (
        "192.0.2.10", "2001:db8::1", "192.0.2.2",
    )]
    assert [proxy.ip for proxy in filter_and_sort_results(
        address_order, sort_by="ip")] == ["192.0.2.2", "192.0.2.10", "2001:db8::1"]


@pytest.mark.parametrize("sort_by", ["bogus"])
def test_unknown_sort_is_rejected(sort_by):
    with pytest.raises(ValueError, match="Urutan"):
        filter_and_sort_results([], sort_by=sort_by)


def test_dedupe_combines_sources_and_keeps_first_candidate():
    first = Proxy("192.0.2.1", 80, Protocol.HTTP, source_ids=("source_a",))
    second = Proxy("192.0.2.1", 80, Protocol.SOCKS5, source_ids=("source_b",))
    [combined] = unique_endpoints([first, second])
    assert combined.protocol is Protocol.HTTP
    assert combined.source_ids == ("source_a", "source_b")


def test_scrape_results_show_incremental_unique_and_duplicate_counts():
    class Source:
        def __init__(self, name, proxies):
            self.name, self.proxies = name, proxies
        async def fetch(self):
            return self.proxies

    first = Proxy("192.0.2.1", 80, Protocol.HTTP)
    second = Proxy("192.0.2.2", 80, Protocol.HTTP)
    results = asyncio.run(scrape_sources([
        Source("A", [first, second]), Source("B", [first]),
    ], workers=2))
    assert [(result.unique_count, result.duplicate_count) for result in results] == [(2, 0), (0, 1)]

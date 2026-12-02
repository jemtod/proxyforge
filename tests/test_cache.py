"""Cache persisted checker output with mock transports and a mock clock."""

import asyncio
from datetime import UTC, datetime

import httpx
import pytest

from proxyforge.checker.cache import CheckCache
from proxyforge.checker.live_checker import LiveChecker
from proxyforge.config import Config
from proxyforge.core.models import Protocol, Proxy, Status


def test_checker_reuses_live_result_and_keeps_source_metadata(tmp_path):
    calls = []

    def client_factory(proxy):
        def handle(request):
            calls.append(request.url)
            return httpx.Response(200)
        return httpx.AsyncClient(transport=httpx.MockTransport(handle))

    checker = LiveChecker(Config(cache_ttl_seconds=60), client_factory=client_factory,
                          cache_path=tmp_path / "checks.sqlite3")
    candidate = Proxy("192.0.2.10", 8080, Protocol.HTTP, source_ids=("one", "two"))
    first = asyncio.run(checker.check_many([candidate]))[0]
    assert first.status is Status.LIVE and len(calls) == 1
    second = asyncio.run(checker.check_many([candidate]))[0]
    assert second == first
    assert len(calls) == 1 and checker.cache_hits == 1


def test_cache_key_includes_test_url_validation_and_requested_protocol(tmp_path):
    path = tmp_path / "cache.sqlite3"
    proxy = Proxy("192.0.2.1", 80, Protocol.HTTP)
    live = Proxy("192.0.2.1", 80, Protocol.HTTP, status=Status.LIVE,
                 checked_at=datetime.now(UTC).isoformat())
    with CheckCache(path, ttl_seconds=60) as cache:
        cache.put(proxy, live, test_url="https://a.example", validation_mode="status")
        assert cache.get(proxy, test_url="https://a.example", validation_mode="status") == live
        assert cache.get(proxy, test_url="https://b.example", validation_mode="status") is None
        assert cache.get(proxy, test_url="https://a.example", validation_mode="ip") is None
        assert cache.get(Proxy(proxy.ip, proxy.port, Protocol.SOCKS5),
                         test_url="https://a.example", validation_mode="status") is None


def test_live_and_dead_results_expire_with_their_configured_bounds(tmp_path, monkeypatch):
    import proxyforge.checker.cache as cache_module

    now = [1000.0]
    monkeypatch.setattr(cache_module.time, "time", lambda: now[0])
    proxy = Proxy("192.0.2.1", 80, Protocol.HTTP)
    live = Proxy(proxy.ip, proxy.port, Protocol.HTTP, status=Status.LIVE,
                 checked_at=datetime.now(UTC).isoformat())
    dead = Proxy(proxy.ip, proxy.port, Protocol.HTTP, status=Status.DEAD,
                 checked_at=datetime.now(UTC).isoformat())
    with CheckCache(tmp_path / "cache.sqlite3", ttl_seconds=120) as cache:
        cache.put(proxy, live, test_url="https://a.example", validation_mode="status")
        cache.put(proxy, dead, test_url="https://b.example", validation_mode="status")
        now[0] += 31
        assert cache.get(proxy, test_url="https://a.example", validation_mode="status") is not None
        assert cache.get(proxy, test_url="https://b.example", validation_mode="status") is None


def test_ttl_zero_disables_checker_cache(tmp_path):
    calls = []

    def factory(proxy):
        return httpx.AsyncClient(transport=httpx.MockTransport(
            lambda request: calls.append(request) or httpx.Response(200)))

    checker = LiveChecker(Config(cache_ttl_seconds=0), client_factory=factory,
                          cache_path=tmp_path / "cache.sqlite3")
    proxy = Proxy("192.0.2.1", 80, Protocol.HTTP)
    asyncio.run(checker.check_many([proxy]))
    asyncio.run(checker.check_many([proxy]))
    assert len(calls) == 2
    assert not (tmp_path / "cache.sqlite3").exists()

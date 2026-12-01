"""Uji checker menggunakan respons tiruan tanpa proxy publik atau GUI."""

import asyncio
from dataclasses import replace

import httpx
import pytest

from proxyforge.checker.live_checker import DETECTION_ORDER, LiveChecker, create_proxy_client
from proxyforge.config import Config
from proxyforge.core.models import Protocol, Proxy, Status


def mock_factory(handler):
    calls, clients = [], []

    def factory(proxy):
        calls.append(proxy)
        client = httpx.AsyncClient(transport=httpx.MockTransport(
            lambda request: handler(proxy, request)), trust_env=False)
        clients.append(client)
        return client
    return factory, calls, clients


@pytest.mark.parametrize("success", list(Protocol))
def test_unknown_protocol_stops_on_first_success(success):
    def handler(proxy, request):
        assert str(request.url) == "https://httpbin.org/ip"
        assert request.method == "GET"
        assert request.extensions["timeout"]["read"] == 3
        return httpx.Response(200 if proxy.protocol == success else 502)
    factory, calls, clients = mock_factory(handler)
    original = Proxy("192.0.2.1", 8080, source="source_a")
    result = asyncio.run(LiveChecker(Config(timeout=3), client_factory=factory).check(original))
    assert [p.protocol for p in calls] == list(DETECTION_ORDER[:DETECTION_ORDER.index(success) + 1])
    assert result.protocol is success
    assert result.status is Status.LIVE
    assert result.response_time_ms >= 0
    assert result.source == original.source
    assert original.protocol is None and original.status is Status.UNCHECKED
    assert all(c.is_closed for c in clients)


@pytest.mark.parametrize("protocol", list(Protocol))
@pytest.mark.parametrize("status_code", [204, 301, 403, 407, 500])
def test_known_protocol_only_and_status_codes(protocol, status_code):
    factory, calls, clients = mock_factory(lambda p, r: httpx.Response(status_code))
    result = asyncio.run(LiveChecker(Config(), client_factory=factory).check(
        Proxy("192.0.2.1", 8080, protocol, status=Status.LIVE, response_time_ms=100)))
    assert len(calls) == 1
    assert result.protocol is protocol
    assert result.status is (Status.LIVE if status_code == 204 else Status.DEAD)
    assert (result.response_time_ms is None) == (status_code != 204)
    assert all(c.is_closed for c in clients)


@pytest.mark.parametrize("error", [httpx.ConnectError, httpx.ProxyError,
                                      httpx.ReadTimeout, httpx.RemoteProtocolError, OSError])
def test_network_failures_try_remaining_protocols(error):
    def handler(proxy, request):
        raise error("gangguan tiruan")
    factory, calls, clients = mock_factory(handler)
    result = asyncio.run(LiveChecker(Config(), client_factory=factory).check(Proxy("192.0.2.1", 80)))
    assert result.status is Status.DEAD
    assert result.protocol is None
    assert result.response_time_ms is None
    assert [p.protocol for p in calls] == list(DETECTION_ORDER)
    assert all(c.is_closed for c in clients)


def test_total_attempt_timeout_closes_client():
    async def handler(request):
        await asyncio.Event().wait()
    clients = []
    def factory(proxy):
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        clients.append(client)
        return client
    async def run():
        checker = LiveChecker(Config(timeout=0.01), client_factory=factory)
        return await asyncio.wait_for(checker.check(Proxy("192.0.2.1", 80)), timeout=2)
    result = asyncio.run(run())
    assert result.status is Status.DEAD
    assert len(clients) == 4 and all(c.is_closed for c in clients)


@pytest.mark.parametrize("error", [RuntimeError, ImportError, asyncio.CancelledError])
def test_program_errors_and_cancellation_propagate(error):
    def handler(proxy, request):
        raise error("uji")
    factory, calls, clients = mock_factory(handler)
    with pytest.raises(error):
        asyncio.run(LiveChecker(Config(), client_factory=factory).check(Proxy("192.0.2.1", 80)))
    assert len(calls) == 1 and all(c.is_closed for c in clients)


def test_response_time_uses_monotonic_clock(monkeypatch):
    ticks = iter([10.0, 10.125])
    monkeypatch.setattr("proxyforge.checker.live_checker.perf_counter", lambda: next(ticks))
    factory, _, _ = mock_factory(lambda p, r: httpx.Response(200))
    result = asyncio.run(LiveChecker(Config(), client_factory=factory).check(Proxy("192.0.2.1", 80)))
    assert result.response_time_ms == 125.0


def test_body_not_downloaded_and_stream_closed():
    class Stream(httpx.AsyncByteStream):
        closed = False
        async def __aiter__(self):
            raise AssertionError("Body tidak perlu diunduh")
            yield b""
        async def aclose(self):
            self.closed = True
    stream = Stream()
    factory, _, clients = mock_factory(lambda p, r: httpx.Response(200, stream=stream))
    result = asyncio.run(LiveChecker(Config(), client_factory=factory).check(Proxy("192.0.2.1", 80)))
    assert result.status is Status.LIVE
    assert stream.closed and clients[0].is_closed


def test_production_clients_configure_proxy_and_disable_environment(monkeypatch):
    clients, transports = [], []
    def client(**kwargs):
        clients.append(kwargs)
        return kwargs
    def transport(url, **kwargs):
        transports.append((url, kwargs))
        return "socks4-transport"
    monkeypatch.setattr("proxyforge.checker.live_checker.httpx.AsyncClient", client)
    monkeypatch.setattr("proxyforge.checker.live_checker.AsyncProxyTransport.from_url", transport)
    for protocol in Protocol:
        create_proxy_client(Proxy("192.0.2.1", 1080, protocol))
    # Urutan enum: HTTP, HTTPS, SOCKS4, SOCKS5.
    assert clients[0]["proxy"] == "http://192.0.2.1:1080"
    assert clients[1]["proxy"] == "https://192.0.2.1:1080"
    assert clients[2]["transport"] == "socks4-transport"
    assert clients[3]["proxy"] == "socks5://192.0.2.1:1080"
    assert transports == [("socks4://192.0.2.1:1080", {"trust_env": False})]
    assert all(c["trust_env"] is False and c["follow_redirects"] is False for c in clients)


def test_check_many_uses_config_and_delivers_callbacks():
    async def run():
        active, peak = 0, 0
        started, finished = [], []
        class Checker(LiveChecker):
            async def check(self, proxy):
                nonlocal active, peak
                active += 1
                peak = max(peak, active)
                await asyncio.sleep(0)
                active -= 1
                return replace(proxy, status=Status.LIVE)
        async def on_start(index, proxy):
            started.append(index)
        async def on_result(index, proxy):
            assert proxy.status is Status.LIVE
            finished.append(index)
        proxies = [Proxy("192.0.2.1", port) for port in range(80, 90)]
        results = await Checker(Config(concurrency=3)).check_many(
            proxies, on_start=on_start, on_result=on_result)
        assert peak == 3
        assert sorted(started) == sorted(finished) == list(range(10))
        assert [r.port for r in results] == list(range(80, 90))
    asyncio.run(run())

"""Pemeriksaan proxy terisolasi dari terminal dan dialog file."""

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import replace
from time import perf_counter

import httpx
from httpx_socks import AsyncProxyTransport

from proxyforge.config import Config
from proxyforge.core.concurrency import run_pool
from proxyforge.core.models import Protocol, Proxy, Status

DETECTION_ORDER = (Protocol.HTTP, Protocol.HTTPS, Protocol.SOCKS5, Protocol.SOCKS4)
ClientFactory = Callable[[Proxy], httpx.AsyncClient]


def create_proxy_client(proxy: Proxy) -> httpx.AsyncClient:
    """Client baru per percobaan: tidak ada fallback koneksi langsung."""
    options = {"trust_env": False, "follow_redirects": False}
    if proxy.protocol is Protocol.SOCKS4:
        # Transport bawaan HTTPX hanya mendukung SOCKS5, bukan SOCKS4.
        transport = AsyncProxyTransport.from_url(proxy.url, trust_env=False)
        return httpx.AsyncClient(transport=transport, **options)
    return httpx.AsyncClient(proxy=proxy.url, **options)


class LiveChecker:
    def __init__(self, config: Config, *, client_factory: ClientFactory = create_proxy_client):
        self.config = config
        self.client_factory = client_factory

    async def check(self, proxy: Proxy) -> Proxy:
        """Catat protokol pertama dengan status 2xx dari URL test.

        Timeout berlaku untuk keseluruhan tiap percobaan, bukan hanya read.
        Waktu respons mengukur sampai header diterima, tanpa mengunduh body.
        Kegagalan jaringan menjadi DEAD; kesalahan program/dependensi diteruskan.
        """
        protocols = (proxy.protocol,) if proxy.protocol is not None else DETECTION_ORDER
        for protocol in protocols:
            candidate = replace(proxy, protocol=protocol, status=Status.UNCHECKED,
                                response_time_ms=None)
            started = perf_counter()
            try:
                async with asyncio.timeout(self.config.timeout):
                    async with self.client_factory(candidate) as client:
                        async with client.stream(
                            "GET", self.config.test_url, timeout=self.config.timeout,
                        ) as response:
                            elapsed = (perf_counter() - started) * 1000
                            if response.is_success:
                                return replace(candidate, status=Status.LIVE,
                                               response_time_ms=elapsed)
            except (httpx.HTTPError, OSError, TimeoutError):
                continue
        return replace(proxy, status=Status.DEAD, response_time_ms=None)

    async def check_many(
        self,
        proxies: Sequence[Proxy],
        *,
        on_start: Callable[[int, Proxy], Awaitable[None]] | None = None,
        on_result: Callable[[int, Proxy], Awaitable[None]] | None = None,
    ) -> list[Proxy]:
        return await run_pool(
            proxies, self.check, workers=self.config.concurrency,
            on_start=on_start, on_result=on_result,
        )

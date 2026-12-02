"""Pemeriksaan proxy terisolasi dari terminal dan dialog file."""

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
import sqlite3
from time import perf_counter

import httpx
from httpx_socks import AsyncProxyTransport

from proxyforge.config import Config
from proxyforge.checker.cache import CheckCache
from proxyforge.checker.validation import read_exit_ip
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
    def __init__(
        self, config: Config, *, client_factory: ClientFactory = create_proxy_client,
        cache_path: str | Path | None = None,
    ):
        self.config = config
        self.client_factory = client_factory
        self.cache_path = cache_path
        self.cache_hits = 0

    async def check(self, proxy: Proxy) -> Proxy:
        """Catat protokol pertama yang lolos mode validasi URL test.

        Timeout berlaku untuk keseluruhan tiap percobaan, bukan hanya read.
        Mode status mengukur sampai header; mode ip mencakup validasi body.
        Kegagalan jaringan menjadi DEAD; kesalahan program/dependensi diteruskan.
        """
        protocols = (proxy.protocol,) if proxy.protocol is not None else DETECTION_ORDER
        for protocol in protocols:
            candidate = replace(proxy, protocol=protocol, status=Status.UNCHECKED,
                                response_time_ms=None, exit_ip=None, checked_at=None)
            started = perf_counter()
            try:
                async with asyncio.timeout(self.config.timeout):
                    async with self.client_factory(candidate) as client:
                        async with client.stream(
                            "GET", self.config.test_url, timeout=self.config.timeout,
                        ) as response:
                            if response.is_success:
                                exit_ip = None
                                if self.config.validation_mode == "ip":
                                    exit_ip = await read_exit_ip(response)
                                    if exit_ip is None:
                                        continue
                                elapsed = (perf_counter() - started) * 1000
                                return replace(candidate, status=Status.LIVE,
                                               response_time_ms=elapsed, exit_ip=exit_ip,
                                               checked_at=datetime.now(UTC).isoformat())
            except (httpx.HTTPError, OSError, TimeoutError):
                continue
        return replace(proxy, status=Status.DEAD, response_time_ms=None,
                       exit_ip=None, checked_at=datetime.now(UTC).isoformat())

    async def check_many(
        self,
        proxies: Sequence[Proxy],
        *,
        on_start: Callable[[int, Proxy], Awaitable[None]] | None = None,
        on_result: Callable[[int, Proxy], Awaitable[None]] | None = None,
    ) -> list[Proxy]:
        self.cache_hits = 0
        if self.cache_path is None or self.config.cache_ttl_seconds == 0:
            return await run_pool(
                proxies, self.check, workers=self.config.concurrency,
                on_start=on_start, on_result=on_result,
            )
        try:
            cache = CheckCache(self.cache_path, ttl_seconds=self.config.cache_ttl_seconds)
        except (OSError, sqlite3.Error):
            cache = None
        if cache is None:
            return await run_pool(
                proxies, self.check, workers=self.config.concurrency,
                on_start=on_start, on_result=on_result,
            )

        async def check_cached(proxy: Proxy) -> Proxy:
            try:
                result = cache.get(proxy, test_url=self.config.test_url,
                                   validation_mode=self.config.validation_mode)
            except (OSError, sqlite3.Error):
                result = None
            if result is not None:
                self.cache_hits += 1
                return result
            result = await self.check(proxy)
            try:
                cache.put(proxy, result, test_url=self.config.test_url,
                          validation_mode=self.config.validation_mode)
            except (OSError, sqlite3.Error):
                pass
            return result

        try:
            return await run_pool(
                proxies, check_cached, workers=self.config.concurrency,
                on_start=on_start, on_result=on_result,
            )
        finally:
            cache.close()

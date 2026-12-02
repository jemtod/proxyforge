"""Kontrak scraper dan pengambilan HTTP yang dapat diuji tanpa jaringan."""

from abc import ABC, abstractmethod
from dataclasses import replace

import httpx

from proxyforge.core.models import Proxy

MAX_SOURCE_BYTES = 5 * 1024 * 1024


class ScraperError(Exception):
    """Kegagalan sumber yang dapat ditampilkan UI tanpa menghentikan sumber lain."""


class BaseScraper(ABC):
    source_id: str
    name: str
    url: str

    def __init__(self, client: httpx.AsyncClient, *, timeout: float = 10.0):
        # Client dimiliki pemanggil agar koneksi dapat dipakai bersama.
        self.client = client
        self.timeout = timeout

    async def fetch(self) -> list[Proxy]:
        try:
            async with self.client.stream(
                "GET", self.url, timeout=self.timeout, follow_redirects=True,
                headers={"User-Agent": "proxyforge/0.1 (public proxy list reader)"},
            ) as streamed:
                streamed.raise_for_status()
                body = bytearray()
                async for chunk in streamed.aiter_bytes(chunk_size=64 * 1024):
                    if len(body) + len(chunk) > MAX_SOURCE_BYTES:
                        raise ScraperError(
                            f"{self.name}: respons sumber melebihi batas {MAX_SOURCE_BYTES // (1024 * 1024)} MiB."
                        )
                    body.extend(chunk)
                headers = {
                    name: value for name, value in streamed.headers.items()
                    if name.lower() not in {"content-encoding", "content-length"}
                }
                response = httpx.Response(
                    streamed.status_code, headers=headers, content=bytes(body),
                    request=streamed.request,
                )
        except ScraperError:
            raise
        except httpx.HTTPError as exc:
            raise ScraperError(f"{self.name}: pengambilan sumber gagal ({exc}).") from exc
        try:
            proxies = self.parse(response)
        except ValueError as exc:
            raise ScraperError(f"{self.name}: format sumber tidak valid ({exc}).") from exc
        # Pertahankan protokol yang berbeda sampai deduplikasi global saat ekspor.
        unique = {}
        source_id = getattr(self, "source_id", None)
        for proxy in proxies:
            if source_id:
                source_ids = tuple(dict.fromkeys((*proxy.source_ids, source_id)))
                proxy = replace(proxy, source_ids=source_ids)
            key = (proxy.ip, proxy.port, proxy.protocol)
            existing = unique.get(key)
            if existing is None:
                unique[key] = proxy
            else:
                source_ids = tuple(dict.fromkeys((*existing.source_ids, *proxy.source_ids)))
                unique[key] = replace(existing, source_ids=source_ids)
        return list(unique.values())

    @abstractmethod
    def parse(self, response: httpx.Response) -> list[Proxy]:
        """Ubah respons sumber menjadi model; lewati baris yang rusak."""

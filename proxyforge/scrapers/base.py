"""Kontrak scraper dan pengambilan HTTP yang dapat diuji tanpa jaringan."""

from abc import ABC, abstractmethod

import httpx

from proxyforge.core.models import Proxy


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
            response = await self.client.get(
                self.url, timeout=self.timeout, follow_redirects=True,
                headers={"User-Agent": "proxyforge/0.1 (public proxy list reader)"},
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise ScraperError(f"{self.name}: pengambilan sumber gagal ({exc}).") from exc
        try:
            proxies = self.parse(response)
        except ValueError as exc:
            raise ScraperError(f"{self.name}: format sumber tidak valid ({exc}).") from exc
        # Pertahankan protokol yang berbeda sampai deduplikasi global saat ekspor.
        unique = {}
        for proxy in proxies:
            unique.setdefault((proxy.ip, proxy.port, proxy.protocol), proxy)
        return list(unique.values())

    @abstractmethod
    def parse(self, response: httpx.Response) -> list[Proxy]:
        """Ubah respons sumber menjadi model; lewati baris yang rusak."""

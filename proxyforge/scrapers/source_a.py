"""Snapshot satu halaman API publik Geonode (maksimal 500 baris)."""

import httpx

from proxyforge.core.models import Protocol, Proxy
from proxyforge.scrapers.base import BaseScraper


class GeonodeScraper(BaseScraper):
    source_id = "source_a"
    name = "Geonode"
    url = ("https://proxylist.geonode.com/api/proxy-list"
           "?limit=500&page=1&sort_by=lastChecked&sort_type=desc")

    def parse(self, response: httpx.Response) -> list[Proxy]:
        payload = response.json()
        if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
            raise ValueError("Field data harus berupa daftar.")
        proxies = []
        for row in payload["data"]:
            if not isinstance(row, dict):
                continue
            protocols = row.get("protocols")
            if not isinstance(protocols, list):
                continue
            port = row.get("port")
            if isinstance(port, str) and port.isascii() and port.isdecimal():
                port = int(port)
            if not isinstance(row.get("ip"), str):
                continue
            for protocol in protocols:
                if not isinstance(protocol, str):
                    continue
                try:
                    proxies.append(Proxy(
                        row["ip"], port, Protocol(protocol.lower()), self.source_id,
                    ))
                except ValueError:
                    continue
        return proxies

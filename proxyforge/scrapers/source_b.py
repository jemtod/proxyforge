"""Parser tabel Free Proxy List berbasis nama kolom."""

import httpx
from bs4 import BeautifulSoup

from proxyforge.core.models import Protocol, Proxy
from proxyforge.scrapers.base import BaseScraper


class FreeProxyListScraper(BaseScraper):
    source_id = "source_b"
    name = "Free Proxy List"
    url = "https://free-proxy-list.net/"

    def parse(self, response: httpx.Response) -> list[Proxy]:
        soup = BeautifulSoup(response.text, "html.parser")
        for table in soup.find_all("table"):
            header_row = table.find("tr")
            if header_row is None:
                continue
            headers = [cell.get_text(" ", strip=True).lower().replace(" ", "")
                       for cell in header_row.find_all(["th", "td"])]
            combined = "ip:port" in headers
            legacy = "ipaddress" in headers and "port" in headers
            if not combined and not legacy:
                continue
            if combined and "protocol" not in headers:
                continue
            proxies = []
            for row in table.find_all("tr")[1:]:
                cells = row.find_all("td")
                if len(cells) != len(headers):
                    continue
                values = dict(zip(headers, (c.get_text(strip=True) for c in cells)))
                try:
                    if combined:
                        host, port = values["ip:port"].rsplit(":", 1)
                        host = host.removeprefix("[").removesuffix("]")
                    else:
                        host, port = values["ipaddress"], values["port"]
                    # Https=Yes dalam tabel lama berarti dukungan CONNECT,
                    # bukan bukti TLS pada koneksi menuju server proxy.
                    protocol = Protocol(values.get("protocol", "http").lower())
                    if not port.isascii() or not port.isdecimal():
                        continue
                    proxies.append(Proxy(host, int(port), protocol, self.source_id))
                except ValueError:
                    continue
            return proxies
        raise ValueError("Tabel dengan kolom alamat proxy tidak ditemukan.")

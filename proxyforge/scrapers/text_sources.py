"""Daftar teks dari repositori publik; tidak menyalin kode sumber penyedia."""

import httpx

from proxyforge.core.models import Protocol, Proxy
from proxyforge.io.readers import parse_proxy_line
from proxyforge.scrapers.base import BaseScraper


class TextListScraper(BaseScraper):
    default_protocol: Protocol | None = None

    def parse(self, response: httpx.Response) -> list[Proxy]:
        proxies = []
        candidate_count = 0
        for line in response.text.removeprefix("\ufeff").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            candidate_count += 1
            try:
                proxy = parse_proxy_line(line, protocol=self.default_protocol,
                                         source=self.source_id)
                if proxy.protocol is None:
                    continue
                proxies.append(proxy)
            except ValueError:
                continue
        if candidate_count and not proxies:
            raise ValueError("Daftar teks tidak berisi alamat/protokol yang dikenali.")
        return proxies


class TheSpeedXScraper(TextListScraper):
    source_id = "thespeedx"
    name = "TheSpeedX (HTTP)"
    url = "https://raw.githubusercontent.com/TheSpeedX/PROXY-List/master/http.txt"
    default_protocol = Protocol.HTTP


class MonosansScraper(TextListScraper):
    source_id = "monosans"
    name = "Monosans"
    url = "https://raw.githubusercontent.com/monosans/proxy-list/main/proxies/all.txt"


class ProxiflyScraper(TextListScraper):
    source_id = "proxifly"
    name = "Proxifly"
    url = "https://raw.githubusercontent.com/proxifly/free-proxy-list/main/proxies/all/data.txt"


class VakhovScraper(TextListScraper):
    source_id = "vakhov"
    name = "Vakhov (HTTP)"
    url = "https://raw.githubusercontent.com/vakhov/fresh-proxy-list/master/http.txt"
    default_protocol = Protocol.HTTP


class MaximilianFeixScraper(TextListScraper):
    source_id = "maximilianfeix"
    name = "MaximilianFeix"
    url = "https://raw.githubusercontent.com/maximilianfeix/free-proxy-list/main/all.txt"


class ProxyScrapeScraper(TextListScraper):
    source_id = "proxyscrape"
    name = "ProxyScrape"
    url = "https://cdn.jsdelivr.net/gh/proxyscrape/free-proxy-list@main/proxies/all/data.txt"


class ProxmintScraper(TextListScraper):
    source_id = "proxmint"
    name = "Proxmint"
    url = "https://raw.githubusercontent.com/proxmint/free-proxy-list/main/proxies/all.txt"


class FusionProxiesScraper(TextListScraper):
    source_id = "fusionproxies"
    name = "FusionProxies"
    url = "https://raw.githubusercontent.com/FusionProxies/free-proxy-list/main/proxies/all.txt"

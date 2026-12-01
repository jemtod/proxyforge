"""Pengolahan hasil tanpa jaringan atau tampilan."""

from collections.abc import Iterable

from proxyforge.core.models import Proxy


def unique_endpoints(proxies: Iterable[Proxy]) -> list[Proxy]:
    """Ambil kandidat pertama per endpoint, sesuai aturan ekspor file."""
    unique = {}
    for proxy in proxies:
        unique.setdefault(proxy.dedupe_key, proxy)
    return list(unique.values())

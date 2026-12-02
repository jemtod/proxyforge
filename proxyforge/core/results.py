"""Pengolahan hasil tanpa jaringan atau tampilan."""

from collections.abc import Iterable
from dataclasses import replace
from ipaddress import ip_address

from proxyforge.core.models import Protocol, Proxy, Status


def unique_endpoints(proxies: Iterable[Proxy]) -> list[Proxy]:
    """Ambil kandidat pertama dan gabungkan ID sumber untuk endpoint duplikat."""
    unique = {}
    for proxy in proxies:
        previous = unique.get(proxy.dedupe_key)
        if previous is None:
            unique[proxy.dedupe_key] = proxy
            continue
        source_ids = tuple(dict.fromkeys((*previous.source_ids, *proxy.source_ids)))
        if source_ids != previous.source_ids:
            unique[proxy.dedupe_key] = replace(previous, source_ids=source_ids)
    return list(unique.values())


def filter_and_sort_results(
    proxies: Iterable[Proxy], *, protocol: Protocol | str | None = None,
    status: Status | str | None = None, min_response_ms: float | None = None,
    max_response_ms: float | None = None, sort_by: str | None = None,
    descending: bool = False,
) -> list[Proxy]:
    """Filter checked results and sort unknown latency/protocol values last."""
    selected = list(proxies)
    if protocol is not None:
        protocol = Protocol(protocol)
        selected = [proxy for proxy in selected if proxy.protocol is protocol]
    if status is not None:
        status = Status(status)
        selected = [proxy for proxy in selected if proxy.status is status]
    if min_response_ms is not None:
        selected = [proxy for proxy in selected
                    if proxy.response_time_ms is not None and proxy.response_time_ms >= min_response_ms]
    if max_response_ms is not None:
        selected = [proxy for proxy in selected
                    if proxy.response_time_ms is not None and proxy.response_time_ms <= max_response_ms]
    if sort_by == "response-time":
        measured = [proxy for proxy in selected if proxy.response_time_ms is not None]
        missing = [proxy for proxy in selected if proxy.response_time_ms is None]
        selected = sorted(measured, key=lambda proxy: proxy.response_time_ms,
                          reverse=descending) + missing
    elif sort_by == "protocol":
        known = [proxy for proxy in selected if proxy.protocol is not None]
        missing = [proxy for proxy in selected if proxy.protocol is None]
        selected = sorted(known, key=lambda proxy: proxy.protocol.value,
                          reverse=descending) + missing
    elif sort_by == "ip":
        selected.sort(key=lambda proxy: (
            ip_address(proxy.ip).version, int(ip_address(proxy.ip)), proxy.port,
        ), reverse=descending)
    elif sort_by == "status":
        selected.sort(key=lambda proxy: proxy.status.value, reverse=descending)
    elif sort_by is not None:
        raise ValueError("Urutan harus response-time, protocol, ip, atau status.")
    return selected

"""Ekspor proxy ke format teks, URL, JSON, atau CSV secara atomik."""

import csv
import json
from collections.abc import Iterable
from io import StringIO
from pathlib import Path

from proxyforge.core.models import Proxy, Status
from proxyforge.core.results import unique_endpoints
from proxyforge.io.writers import _atomic_write, write_live_file, write_proxy_file

EXPORT_FORMATS = ("txt", "urls", "json", "csv")
EXPORT_FIELDS = (
    "ip", "port", "protocol", "source", "status", "response_time_ms",
    "exit_ip", "checked_at", "source_ids", "source_count",
)


def _records(proxies: Iterable[Proxy], *, live_only: bool, require_protocol: bool) -> list[Proxy]:
    selected = []
    for proxy in proxies:
        if live_only and proxy.status is not Status.LIVE:
            continue
        if proxy.protocol is None and (live_only or require_protocol):
            raise ValueError("Format ini membutuhkan protokol proxy yang diketahui.")
        selected.append(proxy)
    return unique_endpoints(selected)


def _record(proxy: Proxy, *, csv_row: bool = False) -> dict[str, object]:
    return {
        "ip": proxy.ip,
        "port": proxy.port,
        "protocol": proxy.protocol.value if proxy.protocol is not None else None,
        "source": proxy.source,
        "status": proxy.status.value,
        "response_time_ms": proxy.response_time_ms,
        "exit_ip": getattr(proxy, "exit_ip", None),
        "checked_at": getattr(proxy, "checked_at", None),
        "source_ids": ";".join(proxy.source_ids) if csv_row else list(proxy.source_ids),
        "source_count": len(proxy.source_ids),
    }


def export_proxies(
    proxies: Iterable[Proxy], path: str | Path, *, format: str = "txt", live_only: bool = False,
) -> int:
    """Simpan endpoint unik, dengan kandidat pertama sebagai pemenang.

    Penyaringan LIVE mendahului deduplikasi. Semua validasi dan serialisasi
    selesai sebelum file tujuan diganti. Nilai kembalian adalah jumlah endpoint
    yang ditulis, termasuk saat format kosong mengganti hasil sebelumnya.
    """
    if format not in EXPORT_FORMATS:
        raise ValueError(f"Format ekspor harus salah satu dari: {', '.join(EXPORT_FORMATS)}.")
    if format == "txt":
        writer = write_live_file if live_only else write_proxy_file
        return writer(proxies, path)

    selected = _records(proxies, live_only=live_only, require_protocol=format == "urls")
    if format == "urls":
        text = "".join(f"{proxy.url}\n" for proxy in selected)
    elif format == "json":
        text = json.dumps([_record(proxy) for proxy in selected], ensure_ascii=False,
                          indent=2, allow_nan=False) + "\n"
    else:
        buffer = StringIO(newline="")
        writer = csv.DictWriter(buffer, fieldnames=EXPORT_FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(_record(proxy, csv_row=True) for proxy in selected)
        text = buffer.getvalue()
    _atomic_write(Path(path), text)
    return len(selected)

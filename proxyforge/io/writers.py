"""Ekspor terkelompok dengan penggantian file secara atomik."""

import os
import json
from collections.abc import Iterable
from dataclasses import replace
from pathlib import Path
from tempfile import NamedTemporaryFile

from proxyforge.core.models import Protocol, Proxy, Status
from proxyforge.io.readers import SOURCE_IDS_PREFIX, TIMING_PREFIX


def _render(proxies: Iterable[Proxy], *, live_only: bool) -> tuple[str, int]:
    groups: dict[Protocol | None, list[Proxy]] = {p: [] for p in Protocol}
    groups[None] = []
    seen: dict[tuple[str, int], tuple[Protocol | None, int]] = {}
    for proxy in proxies:
        if live_only and proxy.status is not Status.LIVE:
            continue
        if live_only and proxy.protocol is None:
            raise ValueError("Proxy live harus memiliki protokol yang diketahui.")
        previous = seen.get(proxy.dedupe_key)
        if previous is not None:
            group_protocol, index = previous
            existing = groups[group_protocol][index]
            source_ids = tuple(dict.fromkeys((*existing.source_ids, *proxy.source_ids)))
            if source_ids != existing.source_ids:
                groups[group_protocol][index] = replace(existing, source_ids=source_ids)
            continue
        seen[proxy.dedupe_key] = (proxy.protocol, len(groups[proxy.protocol]))
        groups[proxy.protocol].append(proxy)
    sections = []
    for protocol, entries in groups.items():
        if not entries:
            continue
        title = protocol.value.upper() if protocol is not None else "UNKNOWN"
        lines = [f"===== {title} =====", ""]
        for proxy in entries:
            if proxy.source_ids:
                lines.append(f"{SOURCE_IDS_PREFIX} {json.dumps(proxy.source_ids, ensure_ascii=False)}")
            # Metadata ada di baris komentar agar baris alamat tetap ip:port.
            if live_only and proxy.response_time_ms is not None:
                lines.append(f"{TIMING_PREFIX} {proxy.response_time_ms!r}")
            lines.append(proxy.endpoint)
        sections.append("\n".join(lines))
    return ("\n\n".join(sections) + "\n" if sections else "# Tidak ada proxy.\n"), len(seen)


def _atomic_write(path: Path, text: str) -> None:
    temporary = None
    try:
        with NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="\n", dir=path.parent,
            prefix=f".{path.name}.", suffix=".tmp", delete=False,
        ) as handle:
            temporary = Path(handle.name)
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def write_proxy_file(proxies: Iterable[Proxy], path: str | Path = "proxy.txt") -> int:
    """Simpan semua endpoint unik; kandidat pertama menang lintas protokol."""
    text, count = _render(proxies, live_only=False)
    _atomic_write(Path(path), text)
    return count


def write_live_file(proxies: Iterable[Proxy], path: str | Path = "live.txt") -> int:
    """Simpan endpoint LIVE saja, beserta metadata waktu respons jika tersedia."""
    text, count = _render(proxies, live_only=True)
    _atomic_write(Path(path), text)
    return count

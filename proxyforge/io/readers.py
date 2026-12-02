"""Pembacaan proxy per baris dengan laporan baris yang tidak valid."""

import re
import json
from dataclasses import dataclass, field, replace
from math import isfinite
from pathlib import Path

from proxyforge.core.models import Protocol, Proxy

SECTION = re.compile(r"^={5}\s*(.*?)\s*={5}$")
ENDPOINT = re.compile(r"^(?:\[([^\[\]]+)\]|([^:\s]+)):([0-9]+)$")
TIMING_PREFIX = "# response_time_ms:"
SOURCE_IDS_PREFIX = "# source_ids:"


@dataclass(frozen=True, slots=True)
class ReadIssue:
    line_number: int
    text: str
    reason: str


@dataclass(slots=True)
class ReadResult:
    proxies: list[Proxy] = field(default_factory=list)
    issues: list[ReadIssue] = field(default_factory=list)
    duplicate_count: int = 0


def parse_proxy_line(
    line: str, *, protocol: Protocol | None = None, source: str = "file",
) -> Proxy:
    """Format IPv6 wajib memakai kurung siku; protokol eksplisit diutamakan."""
    endpoint = line.strip()
    if "://" in endpoint:
        scheme, _, endpoint = endpoint.partition("://")
        try:
            protocol = Protocol(scheme.lower())
        except ValueError as exc:
            raise ValueError("Protokol harus HTTP, HTTPS, SOCKS4, atau SOCKS5.") from exc
    match = ENDPOINT.fullmatch(endpoint)
    if match is None:
        raise ValueError("Gunakan ip:port atau protocol://ip:port tanpa kredensial/path.")
    host = match[1] or match[2]
    return Proxy(host, int(match[3]), protocol, source)


def parse_proxy_text(text: str, *, source: str = "file") -> ReadResult:
    """Baca header dan metadata sendiri; input tidak pernah dianggap sudah live."""
    result = ReadResult()
    protocol = None
    invalid_section = False
    response_time = None
    source_ids = None
    seen = set()
    for number, raw in enumerate(text.removeprefix("\ufeff").splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        if line.startswith("="):
            response_time = None
            source_ids = None
            section = SECTION.fullmatch(line)
            label = section[1].strip().lower() if section else ""
            protocol = None
            invalid_section = False
            if label == "unknown":
                continue
            try:
                protocol = Protocol(label)
            except ValueError:
                invalid_section = True
                result.issues.append(ReadIssue(number, raw, "Header protokol tidak dikenal."))
            continue
        if line.startswith(TIMING_PREFIX):
            response_time = None
            try:
                value = float(line[len(TIMING_PREFIX):].strip())
                if not isfinite(value) or value < 0:
                    raise ValueError("Waktu respons tidak valid.")
                response_time = value
            except ValueError:
                result.issues.append(ReadIssue(number, raw, "Metadata waktu respons tidak valid."))
            continue
        if line.startswith(SOURCE_IDS_PREFIX):
            source_ids = None
            try:
                values = json.loads(line[len(SOURCE_IDS_PREFIX):].strip())
                if (not isinstance(values, list)
                        or any(not isinstance(value, str) or not value for value in values)):
                    raise ValueError
                source_ids = tuple(dict.fromkeys(values))
            except (json.JSONDecodeError, ValueError):
                result.issues.append(ReadIssue(number, raw, "Metadata ID sumber tidak valid."))
            continue
        if line.startswith("#"):
            response_time = None
            source_ids = None
            continue
        timing, response_time = response_time, None
        ids, source_ids = source_ids, None
        try:
            if invalid_section and "://" not in line:
                raise ValueError("Baris berada di bawah header yang tidak dikenal.")
            proxy = parse_proxy_line(
                line, protocol=protocol, source=ids[0] if ids else source,
            )
            proxy = replace(proxy, response_time_ms=timing, source_ids=ids or ())
        except ValueError as exc:
            result.issues.append(ReadIssue(number, raw, str(exc)))
            continue
        key = (proxy.ip, proxy.port, proxy.protocol)
        if key in seen:
            result.duplicate_count += 1
            continue
        seen.add(key)
        result.proxies.append(proxy)
    return result


def read_proxy_file(path: str | Path) -> ReadResult:
    """Baca UTF-8 (termasuk BOM); error file/encoding diteruskan ke pemanggil."""
    path = Path(path)
    return parse_proxy_text(path.read_text(encoding="utf-8-sig"), source=str(path))

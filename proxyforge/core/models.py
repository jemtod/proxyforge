"""Model proxy tanpa ketergantungan jaringan atau antarmuka."""

from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from ipaddress import ip_address
from math import isfinite


class Protocol(StrEnum):
    HTTP = "http"
    HTTPS = "https"
    SOCKS4 = "socks4"
    SOCKS5 = "socks5"


class Status(StrEnum):
    UNCHECKED = "unchecked"
    LIVE = "live"
    DEAD = "dead"


@dataclass(frozen=True, slots=True)
class Proxy:
    ip: str
    port: int
    protocol: Protocol | None = None
    source: str = "file"
    status: Status = Status.UNCHECKED
    response_time_ms: float | None = None
    exit_ip: str | None = None
    checked_at: str | None = None
    source_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "ip", str(ip_address(self.ip)))
        if type(self.port) is not int or not 1 <= self.port <= 65535:
            raise ValueError("Port harus berupa angka 1 sampai 65535.")
        if self.protocol is not None:
            object.__setattr__(self, "protocol", Protocol(self.protocol))
        object.__setattr__(self, "status", Status(self.status))
        if self.response_time_ms is not None:
            value = self.response_time_ms
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError("Waktu respons harus berupa angka.")
            if not isfinite(value) or value < 0:
                raise ValueError("Waktu respons harus terbatas dan tidak negatif.")
        if self.exit_ip is not None:
            if not isinstance(self.exit_ip, str):
                raise ValueError("Exit IP harus berupa teks alamat IP.")
            object.__setattr__(self, "exit_ip", str(ip_address(self.exit_ip)))
        if self.checked_at is not None:
            if not isinstance(self.checked_at, str):
                raise ValueError("Waktu pemeriksaan harus berupa teks ISO 8601.")
            checked = datetime.fromisoformat(self.checked_at)
            if checked.utcoffset() is None:
                raise ValueError("Waktu pemeriksaan harus menyertakan zona waktu.")
            object.__setattr__(self, "checked_at", checked.astimezone(UTC).isoformat())
        if not isinstance(self.source_ids, (tuple, list)):
            raise ValueError("Daftar ID sumber harus berupa kumpulan teks.")
        if any(not isinstance(source_id, str) or not source_id for source_id in self.source_ids):
            raise ValueError("ID sumber harus berupa teks yang tidak kosong.")
        source_ids = tuple(dict.fromkeys(self.source_ids))
        object.__setattr__(self, "source_ids", source_ids)

    @property
    def endpoint(self) -> str:
        host = f"[{self.ip}]" if ":" in self.ip else self.ip
        return f"{host}:{self.port}"

    @property
    def url(self) -> str:
        if self.protocol is None:
            raise ValueError("Protokol proxy belum diketahui.")
        return f"{self.protocol.value}://{self.endpoint}"

    @property
    def dedupe_key(self) -> tuple[str, int]:
        """Identitas endpoint untuk deduplikasi lintas sumber dan protokol."""
        return self.ip, self.port

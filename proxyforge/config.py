"""Validasi dan penyimpanan pengaturan lokal."""

import json
from dataclasses import asdict, dataclass, field
from math import isfinite
from pathlib import Path
from urllib.parse import urlsplit

DEFAULT_SOURCES = (
    "source_a", "source_b", "thespeedx", "monosans", "proxifly", "vakhov",
    "maximilianfeix", "proxyscrape", "proxmint", "fusionproxies",
)


@dataclass(frozen=True)
class Config:
    timeout: float = 10.0
    concurrency: int = 50
    test_url: str = "https://httpbin.org/ip"
    active_sources: list[str] = field(default_factory=lambda: list(DEFAULT_SOURCES))
    validation_mode: str = "status"
    cache_ttl_seconds: int = 300

    def __post_init__(self) -> None:
        if (isinstance(self.timeout, bool)
                or not isinstance(self.timeout, (int, float))
                or not isfinite(self.timeout) or not 0 < self.timeout <= 300):
            raise ValueError("Timeout harus lebih dari 0 dan maksimal 300 detik.")
        if type(self.concurrency) is not int or not 1 <= self.concurrency <= 1000:
            raise ValueError("Jumlah worker harus 1 sampai 1000.")
        if not isinstance(self.test_url, str):
            raise ValueError("URL test harus berupa teks.")
        url = urlsplit(self.test_url)
        if (url.scheme not in {"http", "https"} or not url.hostname
                or url.username is not None or url.password is not None
                or any(char.isspace() for char in self.test_url)):
            raise ValueError("URL test harus HTTP/HTTPS tanpa kredensial atau spasi.")
        try:
            url.port
        except ValueError as exc:
            raise ValueError("Port URL test tidak valid.") from exc
        if (not isinstance(self.active_sources, list)
                or any(not isinstance(item, str) or not item.strip()
                       for item in self.active_sources)
                or len(set(self.active_sources)) != len(self.active_sources)):
            raise ValueError("Sumber aktif harus berupa daftar nama unik.")
        if not isinstance(self.validation_mode, str) or self.validation_mode not in {"status", "ip"}:
            raise ValueError("Mode validasi harus status atau ip.")
        if type(self.cache_ttl_seconds) is not int or not 0 <= self.cache_ttl_seconds <= 86400:
            raise ValueError("TTL cache harus 0 sampai 86400 detik.")

    @classmethod
    def load(cls, path: str | Path = "config.json") -> "Config":
        path = Path(path)
        if not path.exists():
            return cls()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("Isi konfigurasi harus berupa objek JSON.")
            return cls(**data)
        except (ValueError, TypeError) as exc:
            raise ValueError(f"Konfigurasi {path} tidak valid: {exc}") from exc

    def save(self, path: str | Path = "config.json") -> None:
        # Validasi ulang karena daftar sumber masih dapat diubah pemanggil.
        self.__post_init__()
        path = Path(path)
        temporary = path.with_suffix(path.suffix + ".tmp")
        try:
            temporary.write_text(
                json.dumps(asdict(self), indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)

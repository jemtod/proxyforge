"""Cache hasil pemeriksaan lokal dengan masa berlaku."""

import sqlite3
from dataclasses import replace
from pathlib import Path
from threading import RLock
import time

from proxyforge.core.models import Protocol, Proxy, Status


class CheckCache:
    """Cache LIVE sesuai TTL konfigurasi dan DEAD paling lama 30 detik."""

    def __init__(self, path: str | Path, *, ttl_seconds: int):
        if type(ttl_seconds) is not int or ttl_seconds <= 0:
            raise ValueError("TTL cache harus bilangan bulat positif.")
        self.ttl_seconds = ttl_seconds
        self._lock = RLock()
        self._connection = sqlite3.connect(Path(path), timeout=5)
        self._connection.execute("PRAGMA busy_timeout = 5000")
        self._connection.execute(
            """CREATE TABLE IF NOT EXISTS checks (
                ip TEXT NOT NULL,
                port INTEGER NOT NULL,
                requested_protocol TEXT NOT NULL,
                test_url TEXT NOT NULL,
                validation_mode TEXT NOT NULL,
                result_protocol TEXT,
                status TEXT NOT NULL,
                response_time_ms REAL,
                exit_ip TEXT,
                checked_at TEXT NOT NULL,
                cached_at REAL NOT NULL,
                PRIMARY KEY (ip, port, requested_protocol, test_url, validation_mode)
            )"""
        )
        self._connection.commit()

    def __enter__(self) -> "CheckCache":
        return self

    def __exit__(self, *_exc) -> None:
        self.close()

    def close(self) -> None:
        with self._lock:
            self._connection.close()

    @staticmethod
    def _key(proxy: Proxy, test_url: str, validation_mode: str) -> tuple[object, ...]:
        return (
            proxy.ip, proxy.port,
            proxy.protocol.value if proxy.protocol is not None else "",
            test_url, validation_mode,
        )

    def get(self, proxy: Proxy, *, test_url: str, validation_mode: str) -> Proxy | None:
        key = self._key(proxy, test_url, validation_mode)
        now = time.time()
        with self._lock:
            row = self._connection.execute(
                """SELECT result_protocol, status, response_time_ms, exit_ip, checked_at, cached_at
                   FROM checks WHERE ip=? AND port=? AND requested_protocol=?
                   AND test_url=? AND validation_mode=?""",
                key,
            ).fetchone()
            if row is None:
                return None
            status = Status(row[1])
            max_age = min(self.ttl_seconds, 30) if status is Status.DEAD else self.ttl_seconds
            if now - row[5] >= max_age:
                self._connection.execute(
                    """DELETE FROM checks WHERE ip=? AND port=? AND requested_protocol=?
                       AND test_url=? AND validation_mode=?""",
                    key,
                )
                self._connection.commit()
                return None
        protocol = Protocol(row[0]) if row[0] is not None else None
        return replace(
            proxy, protocol=protocol, status=status, response_time_ms=row[2],
            exit_ip=row[3], checked_at=row[4],
        )

    def put(
        self, candidate: Proxy, result: Proxy, *, test_url: str, validation_mode: str,
    ) -> None:
        if result.status is Status.UNCHECKED or result.checked_at is None:
            return
        key = self._key(candidate, test_url, validation_mode)
        with self._lock:
            self._connection.execute(
                """INSERT OR REPLACE INTO checks (
                    ip, port, requested_protocol, test_url, validation_mode,
                    result_protocol, status, response_time_ms, exit_ip, checked_at, cached_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (*key, result.protocol.value if result.protocol is not None else None,
                 result.status.value, result.response_time_ms, result.exit_ip,
                 result.checked_at, time.time()),
            )
            # Cache hanya menyimpan jendela pemeriksaan terakhir, bukan riwayat.
            self._connection.execute("DELETE FROM checks WHERE cached_at < ?", (time.time() - 86400,))
            self._connection.commit()

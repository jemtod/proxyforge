"""Entry point CLI: python main.py."""

import asyncio
from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime
from pathlib import Path
import sys

import httpx
from rich.console import Console
from rich.prompt import Prompt
from rich.text import Text

from proxyforge.checker.live_checker import LiveChecker
from proxyforge.config import Config
from proxyforge.core.models import Status
from proxyforge.core.results import unique_endpoints
from proxyforge.core.scraping import scrape_sources
from proxyforge.io.readers import ReadResult, read_proxy_file
from proxyforge.io.writers import write_live_file, write_proxy_file
from proxyforge.scrapers.registry import SCRAPERS, get_scrapers
from proxyforge.ui.banner import show_banner
from proxyforge.ui.file_picker import FilePickerError, choose_proxy_file
from proxyforge.ui.menu import (
    OperationProgress, ask_choice, farewell, message, numbered_panel,
    show_main_menu, show_protocol_summary, show_settings, show_source_summary,
)


def report_input(console: Console, loaded: ReadResult) -> None:
    if loaded.duplicate_count:
        message(console, f"{loaded.duplicate_count} duplikasi input dilewati.")
    if loaded.issues:
        message(console, f"{len(loaded.issues)} baris/metadata tidak valid.", kind="warning")
        for issue in loaded.issues[:5]:
            message(console, f"Baris {issue.line_number}: {issue.reason}", kind="warning")
        if len(loaded.issues) > 5:
            message(console, f"{len(loaded.issues) - 5} masalah lainnya tidak ditampilkan.")


async def scrape_action(config: Config, console: Console) -> None:
    if not config.active_sources:
        message(console, "Tidak ada sumber aktif. Aktifkan melalui Pengaturan.", kind="warning")
        return
    async with httpx.AsyncClient(trust_env=False) as client:
        scrapers = get_scrapers(config, client)
        with OperationProgress(console, len(scrapers), checking=False) as progress:
            results = await scrape_sources(
                scrapers, workers=config.concurrency,
                on_start=progress.source_started, on_result=progress.source_finished,
            )
    show_source_summary(console, results)
    if all(result.error is not None for result in results):
        message(console, "Semua sumber gagal. proxy.txt sebelumnya dipertahankan.", kind="error")
        return
    proxies = unique_endpoints(p for result in results for p in result.proxies)
    saved = write_proxy_file(proxies)
    show_protocol_summary(console, proxies, title="Proxy unik per protokol")
    message(console, f"{saved} endpoint unik disimpan ke proxy.txt.", kind="ok")


async def check_file(config: Config, console: Console, path: Path) -> None:
    loaded = read_proxy_file(path)
    report_input(console, loaded)
    if not loaded.proxies:
        message(console, "File tidak berisi proxy valid. live.txt sebelumnya dipertahankan.", kind="warning")
        return
    message(console, f"Memeriksa {len(loaded.proxies)} kandidat dari {path.name}.")
    checker = LiveChecker(config, cache_path=Path(".proxyforge-cache.sqlite3"))
    with OperationProgress(console, len(loaded.proxies), checking=True) as progress:
        results = await checker.check_many(
            loaded.proxies, on_start=progress.proxy_started, on_result=progress.proxy_finished,
        )
    live = [p for p in results if p.status is Status.LIVE]
    saved = write_live_file(live)
    message(console, f"{len(live)} live dari {len(results)} total; {len(results) - len(live)} dead.",
            kind="ok" if live else "warning")
    cache_hits = getattr(checker, "cache_hits", 0)
    if cache_hits:
        message(console, f"{cache_hits} hasil pemeriksaan dipakai dari cache.")
    show_protocol_summary(console, unique_endpoints(live), title="Hasil live per protokol")
    message(console, f"{saved} endpoint live unik disimpan ke live.txt.", kind="ok")


def check_action(config: Config, console: Console) -> None:
    message(console, "Pilih file proxy (satu proxy per baris)...")
    path = choose_proxy_file()
    if path is None:
        message(console, "Pemilihan file dibatalkan.")
        return
    asyncio.run(check_file(config, console, path))


def stats_action(console: Console) -> None:
    path = Path("live.txt")
    try:
        loaded = read_proxy_file(path)
        modified = datetime.fromtimestamp(path.stat().st_mtime).astimezone()
    except FileNotFoundError:
        message(console, "Belum ada live.txt. Jalankan checker melalui menu 2.")
        return
    report_input(console, loaded)
    console.print(Text(f"Hasil terakhir: {len(loaded.proxies)} kandidat dalam live.txt\n"
                       f"Waktu file: {modified:%Y-%m-%d %H:%M:%S %Z}"))
    message(console, "Timestamp dapat berubah jika file disunting/disalin. Status live perlu dicek ulang.")
    show_protocol_summary(console, loaded.proxies, title="Statistik hasil tersimpan")


def edit_sources(config: Config, console: Console) -> Config:
    while True:
        keys = list(SCRAPERS) + [key for key in config.active_sources if key not in SCRAPERS]
        rows = []
        for index, key in enumerate(keys, 1):
            label = SCRAPERS[key].name if key in SCRAPERS else f"{key} (tidak dikenal)"
            state = "aktif" if key in config.active_sources else "nonaktif"
            rows.append((str(index), f"[{state}] {label}"))
        numbered_panel(console, "Sumber scraper: pilih nomor untuk beralih", rows + [("0", "Kembali")])
        choice = ask_choice(console, "Pilih sumber", ["0", *map(str, range(1, len(keys) + 1))])
        if choice == "0":
            return config
        key = keys[int(choice) - 1]
        active = list(config.active_sources)
        if key in active:
            active.remove(key)
        else:
            active.append(key)
        candidate = replace(config, active_sources=active)
        try:
            candidate.save()
        except OSError as exc:
            message(console, f"Pengaturan gagal disimpan: {exc}", kind="error")
        else:
            config = candidate
            message(console, "Sumber aktif disimpan ke config.json.", kind="ok")


def settings_action(config: Config, console: Console) -> Config:
    while True:
        show_settings(console, config)
        choice = ask_choice(console, "Pilih pengaturan", ["0", "1", "2", "3", "4", "5"])
        if choice == "0":
            return config
        if choice == "4":
            config = edit_sources(config, console)
            continue
        try:
            if choice == "1":
                value = Prompt.ask("Timeout detik (lebih dari 0, maks. 300)",
                                   default=str(config.timeout), console=console)
                candidate = replace(config, timeout=float(value))
            elif choice == "2":
                value = Prompt.ask("Jumlah worker (1-1000)",
                                   default=str(config.concurrency), console=console)
                candidate = replace(config, concurrency=int(value))
            elif choice == "3":
                value = Prompt.ask("URL test HTTP/HTTPS", default=config.test_url, console=console)
                candidate = replace(config, test_url=value.strip())
            else:
                value = Prompt.ask("Cache TTL detik (0-86400; 0 menonaktifkan)",
                                   default=str(config.cache_ttl_seconds), console=console)
                candidate = replace(config, cache_ttl_seconds=int(value))
            candidate.save()
        except (ValueError, OSError) as exc:
            message(console, f"Pengaturan tidak diubah: {exc}", kind="error")
        else:
            config = candidate
            message(console, "Pengaturan disimpan ke config.json.", kind="ok")


def main(console: Console | None = None, argv: Sequence[str] | None = None) -> int:
    arguments = list(argv) if argv is not None else ([] if console is not None else sys.argv[1:])
    if arguments:
        from proxyforge.cli import run
        return run(arguments, console)
    console = console if console is not None else Console()
    show_banner(console)
    try:
        config = Config.load()
    except (ValueError, OSError) as exc:
        message(console, f"Konfigurasi gagal dibaca: {exc}", kind="error")
        return 1
    while True:
        try:
            show_main_menu(console)
            choice = ask_choice(console, "Pilih menu", ["1", "2", "3", "4", "5"])
        except (EOFError, KeyboardInterrupt):
            farewell(console)
            return 0
        if choice == "5":
            farewell(console)
            return 0
        try:
            if choice == "1":
                asyncio.run(scrape_action(config, console))
            elif choice == "2":
                check_action(config, console)
            elif choice == "3":
                stats_action(console)
            else:
                config = settings_action(config, console)
        except EOFError:
            farewell(console)
            return 0
        except KeyboardInterrupt:
            # Muat ulang jika submenu sempat menyimpan sebelum interupsi.
            try:
                config = Config.load()
            except (ValueError, OSError):
                pass
            message(console, "Operasi dibatalkan. Kembali ke menu utama.", kind="warning")
        except FilePickerError as exc:
            message(console, str(exc), kind="error")
        except (OSError, ValueError, UnicodeError, httpx.HTTPError) as exc:
            message(console, f"Operasi gagal: {exc}", kind="error")
        except ImportError as exc:
            message(console, f"Dependensi belum lengkap: {exc}. Instal ulang requirements.txt.", kind="error")


if __name__ == "__main__":
    raise SystemExit(main())

"""Komponen Rich untuk navigasi, hasil, dan progress operasi."""

from collections import deque
from collections.abc import Sequence
from dataclasses import replace
from statistics import fmean

from rich.console import Console, Group
from rich.live import Live
from rich.panel import Panel
from rich.progress import (
    BarColumn, MofNCompleteColumn, Progress, SpinnerColumn,
    TaskProgressColumn, TimeRemainingColumn,
)
from rich.prompt import Prompt
from rich.table import Table
from rich.text import Text

from proxyforge.config import Config
from proxyforge.core.models import Protocol, Proxy, Status
from proxyforge.core.scraping import SourceResult

PROTOCOL_COLORS = {
    Protocol.HTTP: "cyan", Protocol.HTTPS: "green",
    Protocol.SOCKS4: "yellow", Protocol.SOCKS5: "magenta", None: "default",
}


def protocol_label(protocol: Protocol | None) -> Text:
    return Text(protocol.value.upper() if protocol else "AUTO",
                style=PROTOCOL_COLORS[protocol])


def message(console: Console, text: str, *, kind: str = "info") -> None:
    symbol, style = {"info": ("•", "default"), "ok": ("✓", "green"),
                     "error": ("✗", "red"), "warning": ("!", "yellow")}[kind]
    console.print(Text(f"{symbol} {text}", style=style))


def numbered_panel(console: Console, title: str, rows: Sequence[tuple[str, str]]) -> None:
    table = Table.grid(padding=(0, 1))
    table.add_column(style="bold cyan", no_wrap=True)
    table.add_column(overflow="fold")
    for number, label in rows:
        table.add_row(number, Text(label))
    console.print(Panel(table, title=title, border_style="cyan", expand=False))


def show_main_menu(console: Console) -> None:
    numbered_panel(console, "Menu utama", [
        ("1", "🌐 Scrape proxy dari sumber publik"),
        ("2", "⚡ Cek proxy live/dead (pilih file)"),
        ("3", "📊 Lihat statistik hasil terakhir"),
        ("4", "⚙️ Pengaturan"), ("5", "🚪 Keluar"),
    ])


def ask_choice(console: Console, label: str, choices: list[str]) -> str:
    return Prompt.ask(label, choices=choices, console=console)


def show_settings(console: Console, config: Config) -> None:
    numbered_panel(console, "Pengaturan", [
        ("1", f"Timeout: {config.timeout:g} detik"),
        ("2", f"Worker concurrent: {config.concurrency}"),
        ("3", f"URL test: {config.test_url}"),
        ("4", f"Sumber aktif: {len(config.active_sources)}"),
        ("5", f"Cache pemeriksaan: {config.cache_ttl_seconds} detik (0 nonaktif)"),
        ("0", "Kembali ke menu utama"),
    ])


def show_protocol_summary(console: Console, proxies: Sequence[Proxy], *, title: str) -> None:
    table = Table(title=title, expand=False)
    table.add_column("Protokol", overflow="fold")
    table.add_column("Jumlah", justify="right")
    table.add_column("Min ms", justify="right")
    table.add_column("Rata ms", justify="right")
    for protocol in [*Protocol, None]:
        items = [p for p in proxies if p.protocol is protocol]
        if protocol is None and not items:
            continue
        times = [p.response_time_ms for p in items if p.response_time_ms is not None]
        table.add_row(protocol_label(protocol), str(len(items)),
                      f"{min(times):.1f}" if times else "-",
                      f"{fmean(times):.1f}" if times else "-")
    console.print(table)
    times = [p.response_time_ms for p in proxies if p.response_time_ms is not None]
    if times:
        console.print(Text(f"Tercepat: {min(times):.1f} ms | Rata-rata: {fmean(times):.1f} ms\n"
                           f"Waktu respons tersedia: {len(times)}/{len(proxies)} proxy."))
    else:
        message(console, "Belum ada data waktu respons.")


def show_source_summary(console: Console, results: Sequence[SourceResult]) -> None:
    table = Table(title="Hasil per sumber (sebelum deduplikasi global)")
    table.add_column("Sumber", overflow="fold")
    table.add_column("Record", justify="right")
    table.add_column("Unik", justify="right")
    table.add_column("Duplikat", justify="right")
    table.add_column("Status")
    for result in results:
        table.add_row(Text(result.name), str(len(result.proxies)),
                      str(result.unique_count), str(result.duplicate_count),
                      Text("✗ Gagal", style="red") if result.error else Text("✓ Selesai", style="green"))
    console.print(table)
    for result in results:
        if result.error:
            message(console, result.error, kind="error")


def farewell(console: Console) -> None:
    console.print(Panel(Text("[ proxyforge ]\nSesi selesai. Sampai jumpa."),
                        border_style="cyan", expand=False))


class OperationProgress:
    """Satu Live menjaga progress dan daftar kejadian tetap sinkron."""

    def __init__(self, console: Console, total: int, *, checking: bool):
        self.console = console
        self.checking = checking
        self.active: dict[int, Proxy] = {}
        self.recent: deque[Proxy] = deque(maxlen=5)
        self.source_events: deque[Text] = deque(maxlen=5)
        # Deskripsi panjang diletakkan di luar bar supaya bar tetap muat.
        columns = [SpinnerColumn(), BarColumn(bar_width=None), TaskProgressColumn(),
                   MofNCompleteColumn(), TimeRemainingColumn()]
        if console.width < 50:
            columns.remove(columns[3])
        self.progress = Progress(*columns, console=console, auto_refresh=False, expand=True)
        self.task = self.progress.add_task("Memeriksa" if checking else "Mengambil", total=total)
        self.live = Live(console=console, refresh_per_second=8)

    def __enter__(self):
        self.live.start()
        self._refresh()
        return self

    def __exit__(self, exc_type, exc, traceback):
        self.live.stop()
        # Output non-TTY Rich dapat berhenti tepat pada border terakhir.
        self.console.print()

    def _refresh(self) -> None:
        if self.checking:
            table = Table(expand=True, padding=(0, 0) if self.console.width < 60 else (0, 1))
            table.add_column("Proxy", overflow="fold", ratio=3)
            table.add_column("Jenis", min_width=6, no_wrap=True)
            table.add_column("Hasil", min_width=6, no_wrap=True)
            table.add_column("ms", justify="right", min_width=5, no_wrap=True)
            rows = [(p, "LIVE" if p.status is Status.LIVE else "DEAD") for p in self.recent]
            rows += [(p, "Cek…") for p in list(self.active.values())[-3:]]
            for proxy, state in rows:
                status = (Text("✓ LIVE", style="green") if state == "LIVE" else
                          Text("✗ DEAD", style="red") if state == "DEAD" else Text(state))
                table.add_row(Text(proxy.endpoint), protocol_label(proxy.protocol), status,
                              f"{proxy.response_time_ms:.1f}" if proxy.response_time_ms is not None else "-")
            content = Group(Text(f"Memeriksa proxy | aktif: {len(self.active)} | Ctrl+C: batalkan"),
                            self.progress, table)
        else:
            content = Group(Text("Mengambil sumber publik | Ctrl+C: batalkan"),
                            self.progress, *self.source_events)
        self.live.update(content)

    async def proxy_started(self, index: int, proxy: Proxy) -> None:
        self.active[index] = replace(proxy, status=Status.UNCHECKED, response_time_ms=None)
        self._refresh()

    async def proxy_finished(self, index: int, proxy: Proxy) -> None:
        self.active.pop(index, None)
        self.recent.append(proxy)
        self.progress.advance(self.task)
        self._refresh()

    async def source_started(self, index: int, scraper) -> None:
        self.source_events.append(Text(f"Mengambil {scraper.name}…"))
        self._refresh()

    async def source_finished(self, index: int, result: SourceResult) -> None:
        label = f"✗ {result.name}: gagal" if result.error else f"✓ {result.name}: {len(result.proxies)} record"
        self.source_events.append(Text(label, style="red" if result.error else "green"))
        self.progress.advance(self.task)
        self._refresh()

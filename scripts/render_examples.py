"""Rekam komponen CLI ke SVG/teks memakai data sintetis tanpa jaringan/GUI."""

import asyncio
from io import StringIO
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rich.console import Console
from rich.terminal_theme import MONOKAI

from proxyforge.config import Config
from proxyforge.core.models import Protocol, Proxy, Status
from proxyforge.core.scraping import SourceResult
from proxyforge.scrapers.registry import SCRAPERS
from proxyforge.ui.banner import show_banner
from proxyforge.ui.menu import (
    OperationProgress, farewell, message, numbered_panel, show_main_menu,
    show_protocol_summary, show_settings, show_source_summary,
)

OUTPUT = Path(__file__).resolve().parent.parent / "docs" / "screenshots"


def save(name, render):
    console = Console(file=StringIO(), record=True, width=88, force_terminal=False)
    message(console, "CONTOH SINTETIS: alamat dan waktu bukan hasil proxy publik.")
    render(console)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    # Hilangkan font eksternal supaya gambar tetap mandiri dan dapat dibuka offline.
    svg = console.export_svg(title=f"proxyforge / {name}", clear=False,
                             theme=MONOKAI, unique_id=f"proxyforge-{name}",
                             font_aspect_ratio=0.602)
    start = svg.index("    @font-face")
    end = svg.index(f"    .proxyforge-{name}-matrix")
    svg = svg[:start] + svg[end:]
    svg = svg.replace("font-family: Fira Code, monospace;",
                      "font-family: 'DejaVu Sans Mono', 'Noto Color Emoji', 'Segoe UI Emoji', monospace;")
    (OUTPUT / f"{name}.svg").write_text(svg, encoding="utf-8")
    (OUTPUT / f"{name}.txt").write_text(console.export_text(), encoding="utf-8")
    print(f"Direkam: {name}.svg dan {name}.txt")


def main():
    proxies = [Proxy(f"192.0.2.{index}", 8000 + index, protocol,
                     status=Status.LIVE, response_time_ms=25.0 * index)
               for index, protocol in enumerate(Protocol, 1)]
    def menu(console):
        show_banner(console)
        show_main_menu(console)
    save("menu", menu)

    def scrape(console):
        results = [SourceResult("Contoh sumber A", proxies[:2], unique_count=2),
                   SourceResult("Contoh sumber B", [*proxies[2:], proxies[0]],
                                unique_count=2, duplicate_count=1)]
        async def run():
            with OperationProgress(console, 2, checking=False) as progress:
                for index, result in enumerate(results):
                    await progress.source_finished(index, result)
        asyncio.run(run())
        show_source_summary(console, results)
        show_protocol_summary(console, proxies, title="Proxy unik per protokol")
    save("scrape", scrape)

    def checker(console):
        async def run():
            with OperationProgress(console, 5, checking=True) as progress:
                for index, proxy in enumerate(proxies):
                    await progress.proxy_started(index, proxy)
                    await progress.proxy_finished(index, proxy)
                dead = Proxy("192.0.2.99", 9000, status=Status.DEAD)
                await progress.proxy_started(4, dead)
                await progress.proxy_finished(4, dead)
        asyncio.run(run())
        message(console, "4 live dari 5 total; 1 dead.", kind="ok")
        show_protocol_summary(console, proxies, title="Hasil live per protokol")
    save("checker", checker)

    def stats(console):
        message(console, "Hasil terakhir: 4 kandidat dalam live.txt")
        message(console, "Waktu file: 2026-12-02 10:00:00 WIB (contoh)")
        show_protocol_summary(console, proxies, title="Statistik hasil tersimpan")
    save("stats", stats)
    save("settings", lambda console: show_settings(console, Config()))

    def sources(console):
        numbered_panel(console, "Sumber scraper: pilih nomor untuk beralih", [
            (str(index), f"[aktif] {cls.name}")
            for index, cls in enumerate(SCRAPERS.values(), 1)
        ] + [("0", "Kembali")])
    save("sources", sources)
    save("exit", farewell)


if __name__ == "__main__":
    main()

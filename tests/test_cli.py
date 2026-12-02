"""Navigasi dan integrasi menu tanpa jaringan publik atau display."""

import asyncio
from dataclasses import replace
from io import StringIO
from pathlib import Path

import httpx
import pytest
from rich.console import Console

import main as app
from proxyforge.config import Config
from proxyforge.core.models import Protocol, Proxy, Status
from proxyforge.core.results import unique_endpoints
from proxyforge.core.scraping import scrape_sources
from proxyforge.io.readers import read_proxy_file
from proxyforge.io.writers import write_live_file
from proxyforge.scrapers.base import ScraperError
from proxyforge.scrapers.registry import SCRAPERS
from proxyforge.ui.file_picker import FilePickerError
from proxyforge.ui.menu import OperationProgress, PROTOCOL_COLORS, show_protocol_summary


@pytest.fixture
def terminal(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    output = StringIO()
    console = Console(file=output, width=80, force_terminal=False)
    def inputs(*values):
        iterator = iter(values)
        def read(*args, **kwargs):
            try:
                value = next(iterator)
            except StopIteration:
                raise EOFError from None
            if isinstance(value, BaseException):
                raise value
            return value
        monkeypatch.setattr(console, "input", read)
    return console, output, inputs


def test_main_invalid_choice_stats_empty_and_exit(terminal):
    console, output, inputs = terminal
    inputs("invalid", "3", "5")
    assert app.main(console) == 0
    text = output.getvalue()
    assert "Please select" in text
    assert "Belum ada live.txt" in text
    assert "Sesi selesai" in text
    assert not Path("config.json").exists()


@pytest.mark.parametrize("interrupt", [EOFError(), KeyboardInterrupt()])
def test_main_menu_interrupt_exits_cleanly(terminal, interrupt):
    console, output, inputs = terminal
    inputs(interrupt)
    assert app.main(console) == 0
    assert "Sesi selesai" in output.getvalue()


def test_bad_config_does_not_get_overwritten(terminal):
    console, output, inputs = terminal
    Path("config.json").write_text("bad-json")
    assert app.main(console) == 1
    assert "Konfigurasi gagal" in output.getvalue()
    assert Path("config.json").read_text() == "bad-json"


def test_all_settings_persist_and_apply_to_next_action(terminal, monkeypatch):
    console, output, inputs = terminal
    seen = []
    async def scrape(config, console):
        seen.append(config)
    monkeypatch.setattr(app, "scrape_action", scrape)
    inputs("4", "1", "2.5", "2", "4", "3", "https://example.com/check",
           "4", *map(str, range(1, len(SCRAPERS) + 1)), "0", "0", "1", "5")
    assert app.main(console) == 0
    saved = Config.load()
    assert saved.timeout == 2.5 and saved.concurrency == 4
    assert saved.test_url == "https://example.com/check" and saved.active_sources == []
    assert seen == [saved]


def test_cache_ttl_setting_is_persisted(terminal):
    console, output, inputs = terminal
    inputs("5", "90", "0")
    assert app.settings_action(Config(), console) == Config(cache_ttl_seconds=90)
    assert Config.load().cache_ttl_seconds == 90


@pytest.mark.parametrize("choice,value", [("1", "nan"), ("1", "abc"),
                                         ("2", "0"), ("2", "3.5"), ("3", "ftp://host")])
def test_invalid_setting_keeps_previous_value(terminal, choice, value):
    console, output, inputs = terminal
    inputs(choice, value, "0")
    assert app.settings_action(Config(), console) == Config()
    assert "Pengaturan tidak diubah" in output.getvalue()
    assert not Path("config.json").exists()


def test_failed_settings_save_keeps_memory_and_file(terminal, monkeypatch):
    console, output, inputs = terminal
    def fail(self):
        raise PermissionError("read-only")
    monkeypatch.setattr(Config, "save", fail)
    inputs("1", "3", "4", "1", "0", "0")
    assert app.settings_action(Config(), console) == Config()
    assert "gagal disimpan" in output.getvalue()


def test_unknown_source_can_be_disabled_and_reenabled(terminal):
    console, output, inputs = terminal
    inputs(str(len(SCRAPERS) + 1), "1", "1", "0")
    result = app.edit_sources(Config(active_sources=["source_a", "missing"]), console)
    assert result.active_sources == ["source_a"]
    assert "tidak dikenal" in output.getvalue()


def test_file_dialog_opens_without_path_prompt_and_cancel_preserves_output(terminal, monkeypatch):
    console, output, inputs = terminal
    Path("live.txt").write_text("keep")
    def choose():
        assert "Pilih file proxy" in output.getvalue()
        return None
    monkeypatch.setattr(app, "choose_proxy_file", choose)
    inputs("2", "5")
    assert app.main(console) == 0
    assert "Pemilihan file dibatalkan" in output.getvalue()
    assert Path("live.txt").read_text() == "keep"


@pytest.mark.parametrize("error", [FilePickerError("display tidak tersedia"),
                                  FileNotFoundError("file hilang"), ImportError("modul hilang")])
def test_action_error_returns_to_menu(terminal, monkeypatch, error):
    console, output, inputs = terminal
    def choose():
        raise error
    monkeypatch.setattr(app, "choose_proxy_file", choose)
    inputs("2", "5")
    assert app.main(console) == 0
    assert str(error) in output.getvalue()
    assert output.getvalue().count("Menu utama") == 2


def test_action_interrupt_returns_to_menu(terminal, monkeypatch):
    console, output, inputs = terminal
    def choose():
        raise KeyboardInterrupt
    monkeypatch.setattr(app, "choose_proxy_file", choose)
    inputs("2", "5")
    assert app.main(console) == 0
    assert "Operasi dibatalkan" in output.getvalue()


def test_empty_file_preserves_live_output(terminal):
    console, output, inputs = terminal
    Path("input.txt").write_text("broken\n" * 7)
    Path("live.txt").write_text("keep")
    asyncio.run(app.check_file(Config(), console, Path("input.txt")))
    assert Path("live.txt").read_text() == "keep"
    assert "masalah lainnya" in output.getvalue()


@pytest.mark.parametrize("all_dead", [False, True])
def test_menu_checker_mock_full_flow(terminal, monkeypatch, all_dead):
    console, output, inputs = terminal
    Path("input.txt").write_text("http://192.0.2.1:80\nsocks5://192.0.2.2:1080\nhttp://192.0.2.1:80\n")
    def factory(config, **kwargs):
        def client(proxy):
            return httpx.AsyncClient(transport=httpx.MockTransport(
                lambda r: httpx.Response(200 if proxy.port == 80 and not all_dead else 502)))
        return app.LiveCheckerOriginal(config, client_factory=client)
    monkeypatch.setattr(app, "LiveCheckerOriginal", app.LiveChecker, raising=False)
    monkeypatch.setattr(app, "LiveChecker", factory)
    monkeypatch.setattr(app, "choose_proxy_file", lambda: Path("input.txt"))
    inputs("2", "3", "5")
    assert app.main(console) == 0
    result = read_proxy_file("live.txt")
    assert len(result.proxies) == (0 if all_dead else 1)
    assert "duplikasi input dilewati" in output.getvalue()
    assert f"{0 if all_dead else 1} live dari 2 total" in output.getvalue()
    assert "Statistik hasil tersimpan" in output.getvalue()
    if not all_dead:
        assert result.proxies[0].response_time_ms is not None


class FakeScraper:
    def __init__(self, name, proxies=(), error=None):
        self.name, self.proxies, self.error = name, list(proxies), error
    async def fetch(self):
        await asyncio.sleep(0)
        if self.error:
            raise self.error
        return self.proxies


@pytest.mark.parametrize("mode", ["success", "partial", "failed", "empty", "disabled"])
def test_scraping_dedupe_and_source_failures(terminal, monkeypatch, mode):
    console, output, inputs = terminal
    first = Proxy("192.0.2.1", 80, Protocol.HTTP)
    scrapers = [FakeScraper("A", [first]), FakeScraper("B", [replace(first, protocol=Protocol.HTTPS)])]
    if mode in {"partial", "failed"}:
        scrapers[1] = FakeScraper("B", error=ScraperError("sumber gagal"))
    if mode == "failed":
        scrapers[0] = FakeScraper("A", error=ScraperError("sumber gagal"))
    if mode == "empty":
        scrapers = [FakeScraper("A")]
    monkeypatch.setattr(app, "get_scrapers", lambda config, client: scrapers)
    Path("proxy.txt").write_text("keep")
    asyncio.run(app.scrape_action(Config(active_sources=[] if mode == "disabled" else ["source_a"]), console))
    if mode in {"failed", "disabled"}:
        assert Path("proxy.txt").read_text() == "keep"
    else:
        result = read_proxy_file("proxy.txt")
        assert len(result.proxies) == (0 if mode == "empty" else 1)
        if result.proxies:
            assert result.proxies[0].protocol is Protocol.HTTP


def test_scraping_program_error_is_not_hidden():
    with pytest.raises(RuntimeError, match="bug"):
        asyncio.run(scrape_sources([FakeScraper("A", error=RuntimeError("bug"))], workers=1))


def test_stats_loaded_from_existing_file_without_network(terminal):
    console, output, inputs = terminal
    write_live_file([Proxy("192.0.2.1", 80, Protocol.HTTP, status=Status.LIVE, response_time_ms=10),
                     Proxy("192.0.2.2", 80, Protocol.HTTP, status=Status.LIVE, response_time_ms=30)])
    app.stats_action(console)
    text = output.getvalue()
    assert "Waktu file:" in text
    assert "Tercepat: 10.0 ms" in text and "Rata-rata: 20.0 ms" in text


@pytest.mark.parametrize("width", [40, 80])
def test_progress_updates_and_tables_fit_width(width):
    output = StringIO()
    console = Console(file=output, width=width, force_terminal=False)
    proxy = Proxy("192.0.2.1", 80, Protocol.HTTP, response_time_ms=99)
    async def run():
        with OperationProgress(console, 2, checking=True) as progress:
            await progress.proxy_started(0, proxy)
            assert progress.active[0].response_time_ms is None
            await progress.proxy_finished(0, replace(proxy, status=Status.LIVE))
            await progress.proxy_finished(1, replace(proxy, status=Status.DEAD, response_time_ms=None))
            assert progress.progress.tasks[0].completed == 2
            assert not progress.active and len(progress.recent) == 2
    asyncio.run(run())
    show_protocol_summary(console, [proxy], title="Ringkasan")
    text = output.getvalue()
    assert "LIVE" in text and "DEAD" in text
    assert all(len(line) <= width for line in text.splitlines())


def test_progress_stops_on_exception(terminal):
    console, _, _ = terminal
    progress = OperationProgress(console, 1, checking=False)
    with pytest.raises(ValueError):
        with progress:
            raise ValueError("uji")
    assert not progress.live.is_started


def test_unique_endpoint_keeps_first_protocol():
    first = Proxy("192.0.2.1", 80, Protocol.HTTP)
    assert unique_endpoints([first, replace(first, protocol=Protocol.HTTPS)]) == [first]
    assert PROTOCOL_COLORS == {Protocol.HTTP: "cyan", Protocol.HTTPS: "green",
                               Protocol.SOCKS4: "yellow", Protocol.SOCKS5: "magenta", None: "default"}

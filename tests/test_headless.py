"""Subcommand CLI diuji tanpa dialog dan tanpa jaringan publik."""

from dataclasses import replace
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys

import httpx
import pytest
from rich.console import Console

import main as app
from proxyforge import __version__
from proxyforge import cli
from proxyforge.config import Config
from proxyforge.core.models import Protocol, Proxy
from proxyforge.scrapers.base import ScraperError


@pytest.fixture
def terminal(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    output = StringIO()
    console = Console(file=output, width=80)
    def no_gui():
        raise AssertionError("Headless CLI must not open a GUI")
    monkeypatch.setattr(app, "choose_proxy_file", no_gui)
    return console, output


def mocked_checker(monkeypatch, *, record=None):
    real_checker = cli.LiveChecker
    def build(config, **kwargs):
        if record is not None:
            record.append(config)
        def client(proxy):
            def respond(request):
                if proxy.ip == "192.0.2.1":
                    return httpx.Response(200, json={"origin": "203.0.113.5"})
                return httpx.Response(200, text="<html>blocked</html>")
            return httpx.AsyncClient(transport=httpx.MockTransport(respond))
        return real_checker(config, client_factory=client)
    monkeypatch.setattr(cli, "LiveChecker", build)


@pytest.mark.parametrize("args", [["--help"], ["check", "--help"], ["scrape", "--help"], ["--version"]])
def test_help_and_version_do_not_open_menu_or_write_files(terminal, args):
    console, output = terminal
    with pytest.raises(SystemExit) as result:
        app.main(console, argv=args)
    assert result.value.code == 0
    assert "Menu utama" not in output.getvalue()
    assert not list(Path.cwd().iterdir())


def test_sources_ignores_broken_configuration(terminal):
    console, output = terminal
    Path("config.json").write_text("broken")
    assert cli.run(["sources"], console) == 0
    assert "source_a" in output.getvalue() and "proxifly" in output.getvalue()
    assert Path("config.json").read_text() == "broken"


@pytest.mark.parametrize("args", [
    ["check"], ["unknown"], ["check", "input.txt", "--workers", "0"],
    ["check", "input.txt", "--timeout", "nan"], ["check", "input.txt", "--timeout", "0"],
    ["check", "input.txt", "--protocol", "ftp"], ["check", "input.txt", "--format", "yaml"],
    ["check", "input.txt", "--validation", "invalid"],
    ["check", "input.txt", "--all-results"], ["scrape", "--sources", "missing"],
    ["scrape", "--sources", "source_a,"], ["scrape", "--sources", "source_a,source_a"],
    ["check", "input.txt", "--test-url", "ftp://example.com"],
    ["check", "input.txt", "--cache-ttl", "-1"],
    ["check", "input.txt", "--min-response-ms", "20", "--max-response-ms", "10"],
    ["check", "input.txt", "--descending"],
    ["check", "input.txt", "--status", "dead"],
])
def test_invalid_arguments_exit_two_without_writing(terminal, args):
    console, _ = terminal
    with pytest.raises(SystemExit) as result:
        cli.run(args, console)
    assert result.value.code == 2
    assert not list(Path.cwd().iterdir())


@pytest.mark.parametrize("placement", ["before", "after"])
def test_config_and_session_overrides(terminal, monkeypatch, placement):
    console, _ = terminal
    config = Config(timeout=3, concurrency=2, validation_mode="ip")
    config.save("job.json")
    before = Path("job.json").read_bytes()
    Path("input.txt").write_text("http://192.0.2.1:80\n")
    configs = []
    mocked_checker(monkeypatch, record=configs)
    args = ["check", "input.txt", "--workers", "7", "--timeout", "4", "--validation", "status"]
    if placement == "before":
        args = ["--config", "job.json", *args]
    else:
        args += ["--config", "job.json"]
    assert cli.run(args, console) == 0
    assert configs[0].concurrency == 7 and configs[0].timeout == 4
    assert configs[0].validation_mode == "status"
    assert Path("job.json").read_bytes() == before
    assert not Path("config.json").exists()


def test_config_errors_distinguish_missing_and_invalid(terminal):
    console, _ = terminal
    assert cli.run(["--config", "missing.json", "scrape"], console) == 1
    Path("bad.json").write_text("[]")
    with pytest.raises(SystemExit) as result:
        cli.run(["--config", "bad.json", "scrape"], console)
    assert result.value.code == 2


@pytest.mark.parametrize("contents", [None, "invalid\n", "\n# empty\n"])
def test_invalid_input_preserves_output(terminal, contents):
    console, _ = terminal
    Path("live.json").write_text("previous")
    if contents is not None:
        Path("input.txt").write_text(contents)
    assert cli.run(["check", "input.txt", "--format", "json"], console) == 1
    assert Path("live.json").read_text() == "previous"


@pytest.mark.parametrize("command", ["scrape", "check"])
@pytest.mark.parametrize("via_default", [True, False])
def test_output_cannot_overwrite_config(terminal, command, via_default):
    console, _ = terminal
    config_name = f"{'proxy' if command == 'scrape' else 'live'}.json" if via_default else "config.json"
    Config().save(config_name)
    before = Path(config_name).read_bytes()
    args = ["--config", config_name, command]
    if command == "check":
        args.append("input.txt")
    args += ["--format", "json"]
    if not via_default:
        args += ["--output", config_name]
    with pytest.raises(SystemExit) as result:
        cli.run(args, console)
    assert result.value.code == 2
    assert Path(config_name).read_bytes() == before


@pytest.mark.parametrize("alias", ["same", "symlink", "hardlink"])
def test_output_cannot_overwrite_input_alias(terminal, alias):
    console, _ = terminal
    path = Path("input.txt")
    path.write_text("http://192.0.2.1:80\n")
    output = path if alias == "same" else Path("alias.txt")
    if alias == "symlink":
        output.symlink_to(path)
    elif alias == "hardlink":
        output.hardlink_to(path)
    with pytest.raises(SystemExit) as result:
        cli.run(["check", str(path), "--output", str(output)], console)
    assert result.value.code == 2
    assert path.read_text() == "http://192.0.2.1:80\n"


@pytest.mark.parametrize("format", ["txt", "urls", "json", "csv"])
def test_check_formats_and_ip_validation_end_to_end(terminal, monkeypatch, format):
    console, output = terminal
    Path("input.txt").write_text("http://192.0.2.1:80\nhttp://192.0.2.2:80\n")
    mocked_checker(monkeypatch)
    assert app.main(console, argv=["check", "input.txt", "--validation", "ip", "--format", format]) == 0
    extension = format if format in {"json", "csv"} else "txt"
    body = Path(f"live.{extension}").read_text()
    assert "192.0.2.1" in body and "192.0.2.2" not in body
    assert "1 live out of 2 checked" in output.getvalue()
    assert "203.0.113.5" in output.getvalue()
    if format == "json":
        result = json.loads(body)[0]
        assert result["exit_ip"] == "203.0.113.5" and result["checked_at"].endswith("+00:00")
        assert result["status"] == "live"
    if format == "urls":
        assert body == "http://192.0.2.1:80\n"


def test_cli_filters_and_sorts_exported_results(terminal, monkeypatch):
    console, output = terminal
    Path("input.txt").write_text(
        "http://192.0.2.1:80\nhttp://192.0.2.2:80\nhttp://192.0.2.3:80\n"
    )
    calls = []
    real_checker = cli.LiveChecker

    def build(config, **kwargs):
        def client(proxy):
            def respond(request):
                calls.append(proxy.ip)
                if proxy.ip.endswith(".1"):
                    return httpx.Response(200)
                return httpx.Response(502)
            return httpx.AsyncClient(transport=httpx.MockTransport(respond))
        return real_checker(config, client_factory=client, **kwargs)

    monkeypatch.setattr(cli, "LiveChecker", build)
    assert cli.run([
        "check", "input.txt", "--all-results", "--status", "dead",
        "--sort-by", "ip", "--format", "json",
    ], console) == 0
    records = json.loads(Path("live.json").read_text())
    assert [record["ip"] for record in records] == ["192.0.2.2", "192.0.2.3"]
    assert all(record["status"] == "dead" for record in records)
    assert len(calls) == 3
    assert "3 checked; 2 dead; 2 match filters" in output.getvalue()


def test_all_results_includes_failures(terminal, monkeypatch):
    console, _ = terminal
    Path("input.txt").write_text("http://192.0.2.1:80\nhttp://192.0.2.2:80\n")
    mocked_checker(monkeypatch)
    assert cli.run(["check", "input.txt", "--validation", "ip", "--format", "json", "--all-results"], console) == 0
    results = json.loads(Path("live.json").read_text())
    assert [r["status"] for r in results] == ["live", "dead"]
    assert all(r["checked_at"] for r in results)
    assert results[1]["exit_ip"] is None


def test_forced_protocol_overrides_and_dedupes_candidates(terminal, monkeypatch):
    console, output = terminal
    Path("input.txt").write_text("http://192.0.2.1:80\nsocks5://192.0.2.1:80\n")
    seen = []
    real_checker = cli.LiveChecker
    def checker(config, **kwargs):
        def client(proxy):
            seen.append(proxy.protocol)
            return httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200)))
        return real_checker(config, client_factory=client)
    monkeypatch.setattr(cli, "LiveChecker", checker)
    assert cli.run(["check", "input.txt", "--protocol", "socks4"], console) == 0
    assert seen == [Protocol.SOCKS4]
    assert "1 live out of 1 checked" in output.getvalue()


def test_completed_zero_live_replaces_stale_result(terminal, monkeypatch):
    console, _ = terminal
    Path("input.txt").write_text("http://192.0.2.2:80\n")
    Path("live.json").write_text("stale")
    mocked_checker(monkeypatch)
    assert cli.run(["check", "input.txt", "--validation", "ip", "--format", "json"], console) == 0
    assert json.loads(Path("live.json").read_text()) == []


def test_cancellation_does_not_export_partial_results(terminal, monkeypatch):
    console, output = terminal
    Path("input.txt").write_text("http://192.0.2.1:80\n")
    Path("live.json").write_text("previous")
    class CancelledChecker:
        def __init__(self, config, **kwargs):
            pass
        async def check_many(self, *args, **kwargs):
            raise KeyboardInterrupt
    monkeypatch.setattr(cli, "LiveChecker", CancelledChecker)
    assert cli.run(["check", "input.txt", "--format", "json"], console) == 130
    assert Path("live.json").read_text() == "previous"
    assert "cancelled" in output.getvalue()


class FakeSource:
    name = "Fixture"
    def __init__(self, *, failure=False, empty=False):
        self.failure, self.empty = failure, empty
    async def fetch(self):
        if self.failure:
            raise ScraperError("fixture failure")
        if self.empty:
            return []
        return [Proxy("192.0.2.1", 80, Protocol.HTTP, source="fixture")]


@pytest.mark.parametrize("outcome", ["success", "partial", "failed", "empty", "disabled"])
def test_scrape_cli_exports_and_preserves_failures(terminal, monkeypatch, outcome):
    console, _ = terminal
    sources = [FakeSource(failure=outcome == "failed", empty=outcome == "empty")]
    if outcome == "partial":
        sources.append(FakeSource(failure=True))
    seen = []
    def build(config, client):
        seen.append(config)
        return sources
    monkeypatch.setattr(cli, "get_scrapers", build)
    Config(active_sources=[] if outcome == "disabled" else ["source_a"]).save()
    Path("proxy.json").write_text("previous")
    args = ["scrape", "--format", "json"]
    if outcome != "disabled":
        args += ["--sources", "proxifly", "--workers", "3"]
    code = cli.run(args, console)
    assert code == (1 if outcome in {"failed", "disabled"} else 0)
    if code == 1:
        assert Path("proxy.json").read_text() == "previous"
    else:
        records = json.loads(Path("proxy.json").read_text())
        assert len(records) == (0 if outcome == "empty" else 1)
        assert seen[0].active_sources == ["proxifly"] and seen[0].concurrency == 3
        assert Config.load().active_sources == ["source_a"]


def test_cli_entry_points_help_outside_project(tmp_path):
    root = Path(__file__).resolve().parent.parent
    for script in [root / "main.py", root / "bin" / "proxyforge"]:
        result = subprocess.run([sys.executable, str(script), "--version"], cwd=tmp_path,
                                capture_output=True, text=True, timeout=10)
        assert result.returncode == 0, result.stderr
        assert result.stdout.strip() == f"proxyforge {__version__}"

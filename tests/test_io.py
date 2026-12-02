"""Uji parsing dan ekspor file lokal tanpa jaringan atau GUI."""

from dataclasses import replace
from pathlib import Path

import pytest

from proxyforge.core.models import Protocol, Proxy, Status
from proxyforge.io.readers import parse_proxy_line, parse_proxy_text, read_proxy_file
from proxyforge.io.writers import write_live_file, write_proxy_file

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.mark.parametrize("line,protocol,endpoint", [
    (" 192.0.2.1:8080 ", None, "192.0.2.1:8080"),
    ("http://192.0.2.1:80", Protocol.HTTP, "192.0.2.1:80"),
    ("HTTPS://192.0.2.1:443", Protocol.HTTPS, "192.0.2.1:443"),
    ("socks4://192.0.2.1:1080", Protocol.SOCKS4, "192.0.2.1:1080"),
    ("socks5://[2001:0db8::1]:1080", Protocol.SOCKS5, "[2001:db8::1]:1080"),
    ("[2001:db8::1]:80", None, "[2001:db8::1]:80"),
])
def test_parse_formats(line, protocol, endpoint):
    proxy = parse_proxy_line(line)
    assert proxy.protocol is protocol
    assert proxy.endpoint == endpoint
    assert proxy.status is Status.UNCHECKED


@pytest.mark.parametrize("line", [
    "", "not a proxy", "localhost:80", "256.0.0.1:80", "192.0.2.1",
    "192.0.2.1:0", "192.0.2.1:65536", "192.0.2.1:-1", "192.0.2.1:1.5",
    "192.0.2.1:８０", "192.0.2.1: 80", "192.0.2.1:80 extra",
    "192.0.2.1:80/path", "http://192.0.2.1:80/", "http://192.0.2.1:80?q=x",
    "http://user:pass@192.0.2.1:80", "ftp://192.0.2.1:80", "2001:db8::1:80",
    "socks5://192.0.2.1:80#fragment", "192.0.2.1:80 # note",
])
def test_invalid_line(line):
    with pytest.raises(ValueError):
        parse_proxy_line(line)


def test_fixture_reports_lines_and_duplicates():
    result = read_proxy_file(FIXTURES / "sample_proxy_list.txt")
    assert len(result.proxies) == 5
    assert [p.protocol for p in result.proxies] == [
        None, Protocol.HTTP, Protocol.SOCKS5, Protocol.SOCKS4, Protocol.SOCKS5,
    ]
    assert result.duplicate_count == 1
    assert [i.line_number for i in result.issues] == [9, 10]
    assert result.issues[0].text == "baris salah"
    assert result.issues[0].reason
    assert all(p.source == str(FIXTURES / "sample_proxy_list.txt") for p in result.proxies)


def test_section_case_explicit_override_and_unknown():
    result = parse_proxy_text('''===== hTtPs =====
192.0.2.1:443
socks5://192.0.2.2:1080
===== UNKNOWN =====
192.0.2.3:80
''')
    assert [p.protocol for p in result.proxies] == [Protocol.HTTPS, Protocol.SOCKS5, None]
    assert not result.issues


def test_invalid_section_does_not_inherit_previous_protocol():
    result = parse_proxy_text('''===== HTTP =====
192.0.2.1:80
===== FTP =====
192.0.2.2:80
http://192.0.2.3:80
===== SOCKS4 =====
192.0.2.4:1080
''')
    assert [p.ip for p in result.proxies] == ["192.0.2.1", "192.0.2.3", "192.0.2.4"]
    assert [i.line_number for i in result.issues] == [3, 4]


def test_dedupe_normalized_ip_and_protocol():
    result = parse_proxy_text('''socks5://[2001:0db8::1]:1080
socks5://[2001:db8::1]:1080
http://[2001:db8::1]:1080
[2001:db8::1]:1080
''')
    assert len(result.proxies) == 3 and result.duplicate_count == 1


@pytest.mark.parametrize("text", ["", "\n # komentar\n", "===== HTTP =====\n"])
def test_empty_input(text):
    result = parse_proxy_text(text)
    assert not result.proxies and not result.issues and result.duplicate_count == 0


def test_bom_and_windows_newlines(tmp_path):
    path = tmp_path / "proxies.txt"
    path.write_bytes(b"\xef\xbb\xbf===== HTTP =====\r\n192.0.2.1:80\r\n")
    result = read_proxy_file(path)
    assert len(result.proxies) == 1 and not result.issues
    assert result.proxies[0].protocol is Protocol.HTTP


def test_file_and_encoding_errors_propagate(tmp_path):
    with pytest.raises(FileNotFoundError):
        read_proxy_file(tmp_path / "missing")
    with pytest.raises(IsADirectoryError):
        read_proxy_file(tmp_path)
    path = tmp_path / "bad.txt"
    path.write_bytes(b"\xff\xfe")
    with pytest.raises(UnicodeError):
        read_proxy_file(path)


@pytest.mark.parametrize("value", ["-1", "nan", "inf", "text", ""])
def test_invalid_timing_metadata_is_reported(value):
    result = parse_proxy_text(f"# response_time_ms: {value}\n192.0.2.1:80")
    assert len(result.proxies) == 1
    assert result.proxies[0].response_time_ms is None
    assert result.issues[0].line_number == 1


@pytest.mark.parametrize("boundary", ["===== HTTP =====", "# komentar", "invalid"])
def test_metadata_does_not_leak_across_other_records(boundary):
    result = parse_proxy_text(f"# response_time_ms: 3\n{boundary}\n192.0.2.1:80")
    assert result.proxies[-1].response_time_ms is None


def test_writer_group_order_and_first_endpoint_wins(tmp_path):
    path = tmp_path / "proxy.txt"
    proxies = [
        Proxy("192.0.2.5", 1080, Protocol.SOCKS5),
        Proxy("192.0.2.1", 80, Protocol.HTTP),
        Proxy("192.0.2.1", 80, Protocol.HTTPS),
        Proxy("192.0.2.2", 443, Protocol.HTTPS),
        Proxy("192.0.2.3", 1080, Protocol.SOCKS4),
        Proxy("192.0.2.6", 80),
    ]
    assert write_proxy_file(iter(proxies), path) == 5
    assert path.read_text() == (
        "===== HTTP =====\n\n192.0.2.1:80\n\n"
        "===== HTTPS =====\n\n192.0.2.2:443\n\n"
        "===== SOCKS4 =====\n\n192.0.2.3:1080\n\n"
        "===== SOCKS5 =====\n\n192.0.2.5:1080\n\n"
        "===== UNKNOWN =====\n\n192.0.2.6:80\n"
    )
    result = read_proxy_file(path)
    assert not result.issues
    assert [p.protocol for p in result.proxies] == [*Protocol, None]


def test_live_writer_filters_before_dedupe_and_roundtrips_times(tmp_path):
    path = tmp_path / "live.txt"
    first = Proxy("192.0.2.1", 80, Protocol.HTTP)
    live = replace(first, protocol=Protocol.HTTPS, status=Status.LIVE, response_time_ms=12.3456789)
    proxies = [replace(first, status=Status.DEAD), first, live, live,
               Proxy("2001:db8::1", 1080, Protocol.SOCKS5, status=Status.LIVE)]
    assert write_live_file(proxies, path) == 2
    assert "# response_time_ms: 12.3456789\n192.0.2.1:80" in path.read_text()
    result = read_proxy_file(path)
    assert not result.issues
    assert result.proxies[0].protocol is Protocol.HTTPS
    assert result.proxies[0].response_time_ms == 12.3456789
    assert result.proxies[1].endpoint == "[2001:db8::1]:1080"
    assert result.proxies[1].response_time_ms is None
    assert all(p.status is Status.UNCHECKED for p in result.proxies)


def test_writer_roundtrips_all_contributing_source_ids(tmp_path):
    from proxyforge.core.results import unique_endpoints

    first = Proxy("192.0.2.1", 80, Protocol.HTTP, source_ids=("source_a",))
    duplicate = Proxy("192.0.2.1", 80, Protocol.SOCKS5, source_ids=("proxmint",))
    path = tmp_path / "proxy.txt"
    write_proxy_file(unique_endpoints([first, duplicate]), path)
    assert '# source_ids: ["source_a", "proxmint"]' in path.read_text()
    [restored] = read_proxy_file(path).proxies
    assert restored.source == "source_a"
    assert restored.source_ids == ("source_a", "proxmint")


@pytest.mark.parametrize("writer", [write_proxy_file, write_live_file])
def test_empty_export_replaces_previous_file(tmp_path, writer):
    path = tmp_path / "output.txt"
    path.write_text("stale data")
    assert writer([], path) == 0
    assert path.read_text() == "# Tidak ada proxy.\n"
    assert not read_proxy_file(path).proxies


def test_invalid_live_proxy_preserves_existing_file(tmp_path):
    path = tmp_path / "live.txt"
    path.write_text("existing")
    with pytest.raises(ValueError, match="protokol"):
        write_live_file([Proxy("192.0.2.1", 80, status=Status.LIVE)], path)
    assert path.read_text() == "existing"
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.parametrize("writer", [write_proxy_file, write_live_file])
def test_replace_failure_preserves_original_and_removes_temp(tmp_path, monkeypatch, writer):
    path = tmp_path / "output.txt"
    path.write_text("existing")
    def fail(*args):
        raise PermissionError("simulasi gagal replace")
    monkeypatch.setattr("proxyforge.io.writers.os.replace", fail)
    with pytest.raises(PermissionError):
        writer([Proxy("192.0.2.1", 80, Protocol.HTTP, status=Status.LIVE)], path)
    assert path.read_text() == "existing"
    assert list(tmp_path.iterdir()) == [path]


def test_iterable_failure_preserves_file(tmp_path):
    path = tmp_path / "proxy.txt"
    path.write_text("existing")
    def fail():
        yield Proxy("192.0.2.1", 80)
        raise RuntimeError("gagal menghasilkan data")
    with pytest.raises(RuntimeError):
        write_proxy_file(fail(), path)
    assert path.read_text() == "existing"


def test_default_paths(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert write_proxy_file([]) == 0
    assert write_live_file([]) == 0
    assert (tmp_path / "proxy.txt").is_file()
    assert (tmp_path / "live.txt").is_file()


def test_missing_destination_directory(tmp_path):
    with pytest.raises(FileNotFoundError):
        write_proxy_file([], tmp_path / "missing" / "proxy.txt")


def test_flush_failure_preserves_existing_file(tmp_path, monkeypatch):
    path = tmp_path / "proxy.txt"
    path.write_text("existing")
    def fail(*args):
        raise OSError("simulasi disk gagal")
    monkeypatch.setattr("proxyforge.io.writers.os.fsync", fail)
    with pytest.raises(OSError):
        write_proxy_file([Proxy("192.0.2.1", 80)], path)
    assert path.read_text() == "existing"
    assert list(tmp_path.iterdir()) == [path]


def test_read_check_write_roundtrip_with_mock(tmp_path):
    import asyncio

    import httpx

    from proxyforge.checker.live_checker import LiveChecker
    from proxyforge.config import Config

    source = tmp_path / "input.txt"
    source.write_text("192.0.2.1:80\nsocks5://192.0.2.2:1080\n")
    def factory(proxy):
        return httpx.AsyncClient(transport=httpx.MockTransport(
            lambda request: httpx.Response(200 if proxy.ip == "192.0.2.1" else 502)))
    loaded = read_proxy_file(source)
    checked = asyncio.run(LiveChecker(Config(), client_factory=factory).check_many(loaded.proxies))
    output = tmp_path / "live.txt"
    assert write_live_file(checked, output) == 1
    restored = read_proxy_file(output)
    assert not restored.issues
    assert restored.proxies[0].endpoint == "192.0.2.1:80"
    assert restored.proxies[0].protocol is Protocol.HTTP
    assert restored.proxies[0].response_time_ms == checked[0].response_time_ms

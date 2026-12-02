"""Ekspor terstruktur tidak membutuhkan jaringan atau GUI."""

import csv
from dataclasses import fields, replace
from io import StringIO
import json

import pytest

from proxyforge.core.models import Protocol, Proxy, Status
from proxyforge.io.exports import EXPORT_FIELDS, EXPORT_FORMATS, export_proxies
from proxyforge.io.writers import write_live_file, write_proxy_file


def sample_proxy(**changes):
    """Tetap dapat diuji ketika pengembangan model berjalan paralel."""
    values = {
        "ip": "192.0.2.1", "port": 8080, "protocol": Protocol.HTTP,
        "source": "sumber \"uji\", naïve\nbaris dua", "status": Status.LIVE,
        "response_time_ms": 12.5,
    }
    optional = {"exit_ip": "198.51.100.10", "checked_at": "2026-12-02T03:00:00+00:00"}
    model_fields = {field.name for field in fields(Proxy)}
    values.update({key: value for key, value in optional.items() if key in model_fields})
    values.update(changes)
    return Proxy(**values)


def test_json_schema_and_values(tmp_path):
    proxy = sample_proxy(source_ids=("source_a", "proxmint"))
    path = tmp_path / "proxies.json"
    assert export_proxies([proxy], path, format="json") == 1
    records = json.loads(path.read_text(encoding="utf-8"))
    assert len(records) == 1
    record = records[0]
    assert list(record) == list(EXPORT_FIELDS)
    assert record == {
        "ip": "192.0.2.1", "port": 8080, "protocol": "http",
        "source": proxy.source, "status": "live", "response_time_ms": 12.5,
        "exit_ip": getattr(proxy, "exit_ip", None),
        "checked_at": getattr(proxy, "checked_at", None),
        "source_ids": ["source_a", "proxmint"], "source_count": 2,
    }
    assert "naïve" in path.read_text(encoding="utf-8")


def test_csv_schema_values_and_escaping(tmp_path):
    proxy = sample_proxy(source_ids=("source_a", "proxmint"))
    path = tmp_path / "proxies.csv"
    assert export_proxies([proxy], path, format="csv") == 1
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        assert reader.fieldnames == list(EXPORT_FIELDS)
        records = list(reader)
    assert len(records) == 1
    assert records[0] == {
        "ip": "192.0.2.1", "port": "8080", "protocol": "http",
        "source": proxy.source, "status": "live", "response_time_ms": "12.5",
        "exit_ip": getattr(proxy, "exit_ip", None) or "",
        "checked_at": getattr(proxy, "checked_at", None) or "",
        "source_ids": "source_a;proxmint", "source_count": "2",
    }


def test_urls_formats_protocols_and_ipv6_without_headers(tmp_path):
    proxies = [Proxy("192.0.2.1", 80, Protocol.HTTP),
               Proxy("192.0.2.2", 443, Protocol.HTTPS),
               Proxy("2001:db8::1", 1080, Protocol.SOCKS4),
               Proxy("2001:db8::2", 1080, Protocol.SOCKS5)]
    path = tmp_path / "proxies.txt"
    assert export_proxies(proxies, path, format="urls") == 4
    assert path.read_text() == (
        "http://192.0.2.1:80\nhttps://192.0.2.2:443\n"
        "socks4://[2001:db8::1]:1080\nsocks5://[2001:db8::2]:1080\n"
    )


@pytest.mark.parametrize("format", ["json", "csv"])
def test_missing_metadata_and_unknown_protocol(tmp_path, format):
    path = tmp_path / f"proxies.{format}"
    assert export_proxies([Proxy("192.0.2.1", 80)], path, format=format) == 1
    text = path.read_text()
    if format == "json":
        record = json.loads(text)[0]
        for key in ("protocol", "response_time_ms", "exit_ip", "checked_at"):
            assert record[key] is None
        assert record["status"] == "unchecked"
    else:
        record = list(csv.DictReader(StringIO(text)))[0]
        for key in ("protocol", "response_time_ms", "exit_ip", "checked_at"):
            assert record[key] == ""
        assert record["status"] == "unchecked"


@pytest.mark.parametrize("format", EXPORT_FORMATS)
def test_first_endpoint_wins_across_protocols(tmp_path, format):
    first = sample_proxy(source="first")
    duplicate = replace(first, protocol=Protocol.HTTPS, source="second")
    path = tmp_path / "output"
    assert export_proxies(iter([first, duplicate]), path, format=format) == 1
    text = path.read_text()
    if format == "json":
        assert json.loads(text)[0]["protocol"] == "http"
        assert json.loads(text)[0]["source"] == "first"
    elif format == "csv":
        assert list(csv.DictReader(StringIO(text)))[0]["protocol"] == "http"
    elif format == "urls":
        assert text == first.url + "\n"
    else:
        assert "===== HTTP =====" in text
        assert "HTTPS" not in text


@pytest.mark.parametrize("format", ["json", "csv"])
def test_export_merges_source_attribution_for_duplicate_endpoints(tmp_path, format):
    first = sample_proxy(source="source_a", source_ids=("source_a",))
    duplicate = replace(first, source="proxmint", protocol=Protocol.SOCKS5,
                        source_ids=("proxmint",))
    path = tmp_path / f"results.{format}"
    assert export_proxies([first, duplicate], path, format=format) == 1
    if format == "json":
        [row] = json.loads(path.read_text())
        assert row["source"] == "source_a"
        assert row["source_ids"] == ["source_a", "proxmint"]
        assert row["source_count"] == 2
    else:
        [row] = list(csv.DictReader(StringIO(path.read_text())))
        assert row["source"] == "source_a"
        assert row["source_ids"] == "source_a;proxmint"
        assert row["source_count"] == "2"


@pytest.mark.parametrize("format", EXPORT_FORMATS)
def test_live_filter_happens_before_deduplication(tmp_path, format):
    live = sample_proxy()
    dead = replace(live, protocol=Protocol.HTTPS, status=Status.DEAD)
    unchecked = replace(live, status=Status.UNCHECKED)
    path = tmp_path / "output"
    assert export_proxies([dead, unchecked, live], path, format=format, live_only=True) == 1
    text = path.read_text()
    if format == "json":
        assert json.loads(text)[0]["status"] == "live"
        assert json.loads(text)[0]["protocol"] == "http"
    elif format == "csv":
        record = list(csv.DictReader(StringIO(text)))[0]
        assert record["status"] == "live" and record["protocol"] == "http"
    elif format == "urls":
        assert text == live.url + "\n"
    else:
        assert "===== HTTP =====" in text and "HTTPS" not in text


@pytest.mark.parametrize("format", EXPORT_FORMATS)
def test_empty_export_replaces_previous_file(tmp_path, format):
    path = tmp_path / "output"
    path.write_text("stale")
    assert export_proxies([], path, format=format) == 0
    text = path.read_text()
    if format == "json":
        assert json.loads(text) == []
    elif format == "csv":
        assert text == ",".join(EXPORT_FIELDS) + "\n"
    elif format == "urls":
        assert text == ""
    else:
        assert text == "# Tidak ada proxy.\n"


@pytest.mark.parametrize("live_only", [False, True])
def test_txt_matches_existing_writer(tmp_path, live_only):
    values = [sample_proxy(), Proxy("192.0.2.2", 1080, Protocol.SOCKS5)]
    expected, actual = tmp_path / "expected", tmp_path / "actual"
    writer = write_live_file if live_only else write_proxy_file
    count = writer(values, expected)
    assert export_proxies(values, actual, live_only=live_only) == count
    assert actual.read_bytes() == expected.read_bytes()


@pytest.mark.parametrize("format", EXPORT_FORMATS)
def test_live_without_protocol_preserves_existing_file(tmp_path, format):
    path = tmp_path / "output"
    path.write_text("keep")
    with pytest.raises(ValueError, match="protokol"):
        export_proxies([Proxy("192.0.2.1", 80, status=Status.LIVE)], path,
                       format=format, live_only=True)
    assert path.read_text() == "keep"
    assert list(tmp_path.iterdir()) == [path]


def test_unknown_protocol_urls_does_not_modify_destination(tmp_path):
    path = tmp_path / "urls.txt"
    path.write_text("keep")
    with pytest.raises(ValueError, match="protokol"):
        export_proxies([Proxy("192.0.2.1", 80)], path, format="urls")
    assert path.read_text() == "keep"


def test_live_filter_skips_unknown_protocols_that_are_not_live(tmp_path):
    path = tmp_path / "urls.txt"
    live = sample_proxy()
    values = [Proxy("192.0.2.2", 80),
              Proxy("192.0.2.3", 80, status=Status.DEAD), live]
    assert export_proxies(values, path, format="urls", live_only=True) == 1
    assert path.read_text() == live.url + "\n"


@pytest.mark.parametrize("format", ["", "yaml", "JSON", None])
def test_invalid_format_rejected_before_consuming_input(tmp_path, format):
    path = tmp_path / "output"
    path.write_text("keep")
    def unexpected():
        raise AssertionError("Input must not be consumed")
        yield
    with pytest.raises(ValueError, match="Format ekspor"):
        export_proxies(unexpected(), path, format=format)
    assert path.read_text() == "keep"


@pytest.mark.parametrize("format", EXPORT_FORMATS)
def test_generator_error_preserves_existing_file(tmp_path, format):
    path = tmp_path / "output"
    path.write_text("keep")
    def broken():
        yield sample_proxy()
        raise RuntimeError("input gagal")
    with pytest.raises(RuntimeError, match="input gagal"):
        export_proxies(broken(), path, format=format)
    assert path.read_text() == "keep"
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.parametrize("format", EXPORT_FORMATS)
def test_atomic_replace_failure_preserves_existing_file(tmp_path, monkeypatch, format):
    path = tmp_path / "output"
    path.write_text("keep")
    def fail(*args):
        raise OSError("replace gagal")
    monkeypatch.setattr("proxyforge.io.writers.os.replace", fail)
    with pytest.raises(OSError, match="replace gagal"):
        export_proxies([sample_proxy()], path, format=format)
    assert path.read_text() == "keep"
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -1])
def test_nonfinite_or_negative_timings_cannot_enter_model(value):
    with pytest.raises(ValueError):
        sample_proxy(response_time_ms=value)


def test_json_serialization_error_preserves_existing_file(tmp_path):
    path = tmp_path / "proxies.json"
    path.write_text("keep")
    # Source belum divalidasi saat runtime; error JSON tidak boleh merusak file.
    proxy = sample_proxy(source=object())
    with pytest.raises(TypeError):
        export_proxies([proxy], path, format="json")
    assert path.read_text() == "keep"


@pytest.mark.parametrize("format", EXPORT_FORMATS)
def test_missing_destination_directory_raises(tmp_path, format):
    with pytest.raises(FileNotFoundError):
        export_proxies([sample_proxy()], tmp_path / "missing" / "output", format=format)

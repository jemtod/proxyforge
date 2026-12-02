"""Validasi respons IP dan metadata pemeriksaan tanpa jaringan publik."""

import asyncio
from datetime import UTC, datetime
import gzip
import json

import httpx
import pytest

from proxyforge.checker.live_checker import DETECTION_ORDER, LiveChecker
from proxyforge.checker.validation import MAX_VALIDATION_BYTES, parse_exit_ip
from proxyforge.config import Config
from proxyforge.core.models import Protocol, Proxy, Status


@pytest.mark.parametrize("body,expected", [
    (b'{"origin":"192.0.2.10"}', "192.0.2.10"),
    (b'{"ip":"192.0.2.11"}', "192.0.2.11"),
    (b'{"origin":"192.0.2.10, 198.51.100.2"}', "192.0.2.10"),
    (b'{"origin":"2001:0db8::1, 192.0.2.10"}', "2001:db8::1"),
    (b'{"ip":"2001:0db8::2"}', "2001:db8::2"),
    (b"192.0.2.12\r\n", "192.0.2.12"),
    (b" 2001:0db8::3 \n", "2001:db8::3"),
    (b'\xef\xbb\xbf{"ip":"192.0.2.13"}', "192.0.2.13"),
])
def test_ip_response_formats(body, expected):
    assert parse_exit_ip(body) == expected


@pytest.mark.parametrize("body", [
    b"", b" \n", b"<html>200 OK</html>", b"access denied", b"\xff\xfe",
    b'{"origin":"192.0.2.1"', b'{"origin":null}', b'{"origin":true}',
    b'{"ip":12345}', b'{"ip":["192.0.2.1"]}', b'{"message":"192.0.2.1"}',
    b'"192.0.2.1"', b'["192.0.2.1"]', b"null", b"1234",
    b'{"origin":"192.0.2.1,invalid"}', b'{"origin":"192.0.2.1,"}',
    b'{"origin":"invalid","ip":"192.0.2.1"}', b'{"ip":"192.0.2.1,192.0.2.2"}',
    b"192.0.2.1, 192.0.2.2", b"192.0.2.1:80", b"[2001:db8::1]",
    b'{"origin":"fe80::1%eth0"}', b'{"origin":"999.0.0.1"}',
    b'{"ip":"192.0.2.1"} trailing data',
])
def test_invalid_body_is_rejected(body):
    assert parse_exit_ip(body) is None


@pytest.mark.parametrize("body", [
    b"[" * 2000 + b"0" + b"]" * 2000,
    b'{"origin":' + b"9" * 5000 + b"}",
])
def test_pathological_json_does_not_abort_batch(body):
    assert len(body) < MAX_VALIDATION_BYTES
    assert parse_exit_ip(body) is None
    checker, clients, _ = make_checker(lambda proxy, request: httpx.Response(
        200, content=body if proxy.ip == "192.0.2.1" else b'{"ip":"192.0.2.10"}'))
    results = asyncio.run(checker.check_many([
        Proxy("192.0.2.1", 80, Protocol.HTTP),
        Proxy("192.0.2.2", 80, Protocol.HTTP),
    ]))
    assert [result.status for result in results] == [Status.DEAD, Status.LIVE]
    assert all(client.is_closed for client in clients)


def test_unexpected_json_parser_program_error_propagates(monkeypatch):
    def fail(text):
        raise RuntimeError("parser bug")
    monkeypatch.setattr("proxyforge.checker.validation.json.loads", fail)
    with pytest.raises(RuntimeError, match="parser bug"):
        parse_exit_ip(b'{"ip":"192.0.2.10"}')


class BodyStream(httpx.AsyncByteStream):
    def __init__(self, chunks, *, error=None, stall=False):
        self.chunks = chunks
        self.error = error
        self.stall = stall
        self.closed = False
        self.read_chunks = 0

    async def __aiter__(self):
        if self.stall:
            await asyncio.Event().wait()
        if self.error is not None:
            raise self.error
        for chunk in self.chunks:
            self.read_chunks += 1
            yield chunk

    async def aclose(self):
        self.closed = True


def make_checker(handler, *, mode="ip", timeout=1):
    clients, candidates = [], []
    def factory(proxy):
        candidates.append(proxy)
        client = httpx.AsyncClient(transport=httpx.MockTransport(
            lambda request: handler(proxy, request)))
        clients.append(client)
        return client
    return LiveChecker(Config(validation_mode=mode, timeout=timeout), client_factory=factory), clients, candidates


@pytest.mark.parametrize("body,expected", [
    (b'{"origin":"192.0.2.10"}', "192.0.2.10"),
    (b'{"ip":"2001:0db8::1"}', "2001:db8::1"),
    (b"192.0.2.11", "192.0.2.11"),
])
def test_success_collects_ip_and_timestamp_and_clears_stale_candidate_metadata(body, expected):
    stream = BodyStream([body[:5], body[5:]])
    checker, clients, candidates = make_checker(lambda p, r: httpx.Response(200, stream=stream))
    original = Proxy("192.0.2.1", 8080, Protocol.HTTP, status=Status.LIVE,
                     response_time_ms=1, exit_ip="192.0.2.2", checked_at="2000-01-01T00:00:00Z")
    before = datetime.now(UTC)
    result = asyncio.run(checker.check(original))
    after = datetime.now(UTC)
    assert result.status is Status.LIVE
    assert result.exit_ip == expected
    assert result.response_time_ms >= 0
    assert before <= datetime.fromisoformat(result.checked_at) <= after
    assert datetime.fromisoformat(result.checked_at).utcoffset().total_seconds() == 0
    assert candidates[0].exit_ip is None and candidates[0].checked_at is None
    assert candidates[0].response_time_ms is None and candidates[0].status is Status.UNCHECKED
    assert original.exit_ip == "192.0.2.2"
    assert stream.closed and all(c.is_closed for c in clients)


def test_unknown_proxy_continues_after_invalid_success_body():
    streams = []
    def handler(proxy, request):
        body = b'{"origin":"192.0.2.8"}' if proxy.protocol is Protocol.SOCKS5 else b"<html>login</html>"
        stream = BodyStream([body])
        streams.append(stream)
        return httpx.Response(200, stream=stream)
    checker, clients, candidates = make_checker(handler)
    result = asyncio.run(checker.check(Proxy("192.0.2.1", 8080)))
    assert result.status is Status.LIVE and result.protocol is Protocol.SOCKS5
    assert result.exit_ip == "192.0.2.8"
    assert [c.protocol for c in candidates] == list(DETECTION_ORDER[:3])
    assert all(s.closed for s in streams) and all(c.is_closed for c in clients)


@pytest.mark.parametrize("body", [b"", b"<html>blocked</html>", b'{"origin":"invalid"}',
                                 b'{"origin":"192.0.2.1"'])
def test_invalid_success_body_becomes_dead_with_fresh_metadata(body):
    checker, clients, candidates = make_checker(lambda p, r: httpx.Response(200, content=body))
    original = Proxy("192.0.2.1", 80, Protocol.HTTP, status=Status.LIVE,
                     response_time_ms=1, exit_ip="192.0.2.2", checked_at="2000-01-01T00:00:00Z")
    result = asyncio.run(checker.check(original))
    assert result.status is Status.DEAD and result.protocol is Protocol.HTTP
    assert result.exit_ip is None and result.response_time_ms is None
    assert result.checked_at != original.checked_at
    assert datetime.fromisoformat(result.checked_at).utcoffset().total_seconds() == 0
    assert len(candidates) == 1 and all(c.is_closed for c in clients)


def test_non_2xx_does_not_parse_valid_ip_body():
    stream = BodyStream([], error=AssertionError("Body tidak boleh dibaca"))
    checker, clients, _ = make_checker(lambda p, r: httpx.Response(302, stream=stream))
    result = asyncio.run(checker.check(Proxy("192.0.2.1", 80, Protocol.HTTP)))
    assert result.status is Status.DEAD and result.exit_ip is None
    assert stream.closed and all(c.is_closed for c in clients)


@pytest.mark.parametrize("extra", [0, 1])
def test_body_limit_boundary(extra):
    payload = b'{"ip":"192.0.2.10"}'
    body = payload + b" " * (MAX_VALIDATION_BYTES - len(payload) + extra)
    stream = BodyStream([body[index:index + 1000] for index in range(0, len(body), 1000)])
    checker, clients, _ = make_checker(lambda p, r: httpx.Response(200, stream=stream))
    result = asyncio.run(checker.check(Proxy("192.0.2.1", 80, Protocol.HTTP)))
    assert result.status is (Status.LIVE if extra == 0 else Status.DEAD)
    assert stream.closed and all(c.is_closed for c in clients)


def test_oversized_body_stops_reading_and_closes_stream():
    stream = BodyStream([b"x" * 4096 for _ in range(100)])
    checker, clients, _ = make_checker(lambda p, r: httpx.Response(200, stream=stream))
    result = asyncio.run(checker.check(Proxy("192.0.2.1", 80, Protocol.HTTP)))
    assert result.status is Status.DEAD
    assert stream.read_chunks < 100
    assert stream.closed and all(c.is_closed for c in clients)


def test_limit_applies_to_decompressed_body():
    body = b'{"ip":"192.0.2.10"}' + b" " * MAX_VALIDATION_BYTES
    compressed = gzip.compress(body)
    assert len(compressed) < 1000
    checker, clients, _ = make_checker(lambda p, r: httpx.Response(
        200, stream=BodyStream([compressed]), headers={"Content-Encoding": "gzip"}))
    result = asyncio.run(checker.check(Proxy("192.0.2.1", 80, Protocol.HTTP)))
    assert result.status is Status.DEAD and all(c.is_closed for c in clients)


def test_body_download_is_inside_attempt_timeout():
    streams = []
    def handler(proxy, request):
        stream = BodyStream([], stall=True)
        streams.append(stream)
        return httpx.Response(200, stream=stream)
    checker, clients, _ = make_checker(handler, timeout=0.01)
    result = asyncio.run(checker.check(Proxy("192.0.2.1", 80)))
    assert result.status is Status.DEAD and len(streams) == 4
    assert all(s.closed for s in streams) and all(c.is_closed for c in clients)


def test_body_read_is_included_in_latency(monkeypatch):
    clock = [10.0]
    class DelayedStream(BodyStream):
        async def __aiter__(self):
            clock[0] += 0.125
            yield b'{"ip":"192.0.2.10"}'
    monkeypatch.setattr("proxyforge.checker.live_checker.perf_counter", lambda: clock[0])
    checker, _, _ = make_checker(lambda p, r: httpx.Response(200, stream=DelayedStream([])))
    result = asyncio.run(checker.check(Proxy("192.0.2.1", 80, Protocol.HTTP)))
    assert result.response_time_ms == 125.0


@pytest.mark.parametrize("error", [RuntimeError("bug"), asyncio.CancelledError()])
def test_body_program_error_and_cancellation_propagate(error):
    stream = BodyStream([], error=error)
    checker, clients, _ = make_checker(lambda p, r: httpx.Response(200, stream=stream))
    with pytest.raises(type(error)):
        asyncio.run(checker.check(Proxy("192.0.2.1", 80, Protocol.HTTP)))
    assert stream.closed and all(c.is_closed for c in clients)


def test_body_transport_error_is_a_failed_attempt():
    stream = BodyStream([], error=httpx.RemoteProtocolError("truncated body"))
    checker, clients, _ = make_checker(lambda p, r: httpx.Response(200, stream=stream))
    result = asyncio.run(checker.check(Proxy("192.0.2.1", 80, Protocol.HTTP)))
    assert result.status is Status.DEAD
    assert stream.closed and all(c.is_closed for c in clients)


def test_status_mode_keeps_header_only_behavior_and_stamps_time():
    stream = BodyStream([], error=AssertionError("Body tidak boleh dibaca"))
    checker, clients, _ = make_checker(lambda p, r: httpx.Response(204, stream=stream), mode="status")
    result = asyncio.run(checker.check(Proxy("192.0.2.1", 80, Protocol.HTTP, exit_ip="192.0.2.2")))
    assert result.status is Status.LIVE and result.exit_ip is None
    assert result.checked_at is not None
    assert stream.closed and all(c.is_closed for c in clients)


@pytest.mark.parametrize("mode", ["", "auto", "IP", None, True, []])
def test_invalid_validation_setting(mode):
    with pytest.raises(ValueError, match="Mode validasi"):
        Config(validation_mode=mode)


def test_config_mode_roundtrip_and_old_defaults(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"timeout": 3}), encoding="utf-8")
    assert Config.load(path).validation_mode == "status"
    Config(validation_mode="ip").save(path)
    assert Config.load(path).validation_mode == "ip"


def test_model_normalizes_exit_ip_and_checked_timestamp():
    proxy = Proxy("192.0.2.1", 80, exit_ip="2001:0db8::1", checked_at="2026-12-02T07:00:00+07:00")
    assert proxy.exit_ip == "2001:db8::1"
    assert proxy.checked_at == "2026-12-02T00:00:00+00:00"


@pytest.mark.parametrize("exit_ip", ["invalid", 1234, True])
def test_model_rejects_invalid_exit_ip(exit_ip):
    with pytest.raises(ValueError):
        Proxy("192.0.2.1", 80, exit_ip=exit_ip)


@pytest.mark.parametrize("checked_at", ["invalid", "2026-12-02", "2026-12-02T07:00:00", 1234])
def test_model_rejects_invalid_or_naive_timestamp(checked_at):
    with pytest.raises(ValueError):
        Proxy("192.0.2.1", 80, checked_at=checked_at)

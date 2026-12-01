import pytest

from proxyforge.core.models import Protocol, Proxy, Status


def test_unknown_protocol_and_endpoint_identity():
    proxy = Proxy("192.0.2.1", 8080)
    assert proxy.protocol is None
    assert proxy.status == Status.UNCHECKED
    assert proxy.dedupe_key == Proxy("192.0.2.1", 8080, Protocol.HTTP).dedupe_key
    with pytest.raises(ValueError, match="belum diketahui"):
        _ = proxy.url


def test_ipv6_normalization_and_url():
    proxy = Proxy("2001:0db8::1", 1080, "socks5")
    assert proxy.ip == "2001:db8::1"
    assert proxy.protocol is Protocol.SOCKS5
    assert proxy.url == "socks5://[2001:db8::1]:1080"


@pytest.mark.parametrize("changes", [
    {"ip": "invalid"}, {"port": 0}, {"port": 65536}, {"port": True},
    {"port": "80"}, {"protocol": "ftp"}, {"status": "unknown"},
    {"response_time_ms": -1}, {"response_time_ms": float("nan")},
    {"response_time_ms": float("inf")}, {"response_time_ms": True},
])
def test_invalid_proxy(changes):
    data = {"ip": "192.0.2.1", "port": 80} | changes
    with pytest.raises(ValueError):
        Proxy(**data)


def test_live_response_time():
    proxy = Proxy("192.0.2.1", 443, "https", status="live", response_time_ms=12.5)
    assert proxy.status is Status.LIVE
    assert proxy.response_time_ms == 12.5

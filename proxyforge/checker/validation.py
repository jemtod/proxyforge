"""Validasi body endpoint test dengan batas data yang dibaca."""

import json
from ipaddress import ip_address

import httpx

MAX_VALIDATION_BYTES = 64 * 1024


def parse_exit_ip(body: bytes) -> str | None:
    """Terima JSON origin/ip atau teks IP; hasil berasal dari endpoint test."""
    try:
        text = body.decode("utf-8-sig").strip()
    except UnicodeDecodeError:
        return None
    if not text:
        return None
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        value = text
        multiple = False
    except (RecursionError, ValueError):
        # JSON bertingkat terlalu dalam atau integer melampaui batas parser.
        return None
    else:
        if not isinstance(payload, dict):
            return None
        if "origin" in payload:
            value = payload["origin"]
            multiple = True
        else:
            value = payload.get("ip")
            multiple = False
    if not isinstance(value, str) or "%" in value:
        return None
    parts = value.split(",") if multiple else [value]
    try:
        # Semua alamat pada origin harus valid, termasuk entri setelah yang pertama.
        addresses = [str(ip_address(part.strip())) for part in parts]
    except ValueError:
        return None
    return addresses[0]


async def read_exit_ip(response: httpx.Response) -> str | None:
    """Batasi body sesudah dekompresi; body rusak/terlalu besar tidak lolos."""
    body = bytearray()
    async for chunk in response.aiter_bytes(chunk_size=4096):
        if len(body) + len(chunk) > MAX_VALIDATION_BYTES:
            return None
        body.extend(chunk)
    return parse_exit_ip(bytes(body))

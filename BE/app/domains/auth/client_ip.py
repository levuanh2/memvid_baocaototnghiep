"""Which address a request really came from (V9.6, D15).

`X-Forwarded-For` is written by whoever sent the request. Every proxy APPENDS the address it
saw, so the only entries worth anything are the ones added by proxies we run or pay for, read
from the right. The leftmost entry is whatever the client typed; trusting it (the code before
V9.6 did) lets anyone pick a fresh "IP" per request and walk past every per-IP limit.

Rule:
- The TCP peer is the only address nobody can forge. If it is not a trusted proxy, it is the
  client, and forwarded headers are ignored.
- If it is a trusted proxy, walk `X-Forwarded-For` from the right, skipping trusted proxies.
  The first address that is not trusted is the client.
- A malformed entry stops the walk: the last trusted hop is returned. That is conservative (the
  limit then applies to the proxy's address) but never lets a forged value through.

Trusted proxies come from `TRUSTED_PROXY_CIDRS` (comma-separated CIDRs or addresses). Unset or
empty means trust nobody. That is safe, but behind Cloudflare every user then shares the edge
address in the per-IP limits, so production must set it to the proxies actually in front of the
backend (owner decision D15, see docs/release/v9.6/CLIENT_IP.md).
"""
from __future__ import annotations

import ipaddress
import os
from typing import Iterable, Sequence

Network = ipaddress.IPv4Network | ipaddress.IPv6Network


def parse_trusted(spec: str) -> tuple[Network, ...]:
    """CIDRs from a comma list. A bad entry raises: a typo must not silently trust nobody.

    A network wider than /8 (IPv4) or /16 (IPv6), such as 0.0.0.0/0 or ::/0, also raises: it
    would make any direct client a "proxy" and its X-Forwarded-For the rate-limit identity
    (Codex V9.6 #261 P2). No real proxy range is that wide."""
    out = []
    for part in (spec or "").split(","):
        part = part.strip()
        if part:
            net = ipaddress.ip_network(part, strict=False)
            if net.prefixlen < (8 if net.version == 4 else 16):
                raise ValueError(f"TRUSTED_PROXY_CIDRS entry {part} is too wide to be a proxy range")
            out.append(net)
    return tuple(out)


def trusted_from_env() -> tuple[Network, ...]:
    return parse_trusted(os.getenv("TRUSTED_PROXY_CIDRS", ""))


def _ip(value: str):
    try:
        return ipaddress.ip_address((value or "").strip())
    except ValueError:
        return None


def _is_trusted(addr, trusted: Sequence[Network]) -> bool:
    if addr is None:
        return False
    if getattr(addr, "ipv4_mapped", None):
        addr = addr.ipv4_mapped
    return any(addr.version == n.version and addr in n for n in trusted)


def client_ip(peer: str | None, forwarded_for: Iterable[str], trusted: Sequence[Network]) -> str:
    """The client address for rate limiting. `forwarded_for` is every X-Forwarded-For header."""
    peer = (peer or "").strip()
    last_trusted = peer or "unknown"
    if not _is_trusted(_ip(peer), trusted):
        return last_trusted
    hops = [h.strip() for header in forwarded_for for h in (header or "").split(",")]
    for hop in reversed(hops):
        addr = _ip(hop)
        if addr is None:
            return last_trusted
        if not _is_trusted(addr, trusted):
            return str(addr)
        last_trusted = str(addr)
    return last_trusted

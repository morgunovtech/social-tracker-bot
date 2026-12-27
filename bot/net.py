"""Where the bot may connect when the address came from someone else.

A link in a profile's description is someone else's text, and so is every
redirect behind it: it may lead only to the public internet, never to the
bot's own server, its network or a cloud's metadata address. The
judgement of TofsDevOps (utils/net.py there), and fec0::/10 refused too."""

from __future__ import annotations

import errno
import ipaddress

import aiohttp

_NAT64 = ipaddress.ip_network("64:ff9b::/96")


def is_public_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """Globally routable, not reserved, not multicast; an IPv4 address
    wrapped into IPv6 (::ffff:…, 6to4, Teredo, NAT64) is judged by itself."""
    if ip.version == 6:
        if ip in _NAT64:
            return is_public_ip(ipaddress.IPv4Address(int(ip) & 0xFFFF_FFFF))
        inner = ip.ipv4_mapped or ip.sixtofour or (ip.teredo[1] if ip.teredo else None)
        if inner is not None:
            return is_public_ip(inner)
        if ip.is_site_local:     # fec0::/10: retired, private, and yet is_global
            return False
    return ip.is_global and not ip.is_reserved and not ip.is_multicast


def all_public(addresses: list[str]) -> bool:
    """There is an address, and every one of them is public. What does not
    read as an address is not a public one."""
    try:
        return bool(addresses) and all(is_public_ip(ipaddress.ip_address(a)) for a in addresses)
    except ValueError:
        return False


class PrivateAddressError(OSError):
    def __init__(self, host: str):
        super().__init__(errno.EACCES, "not a public address")
        self.host = host


class GuardedConnector(aiohttp.TCPConnector):
    """TCPConnector that connects only to public addresses. It judges the
    very addresses the connection is about to use, so a name that answers
    differently a moment after a check gets nowhere.

    The hook is aiohttp's internal `_resolve_host` (aiohttp==3.14.5 in
    requirements.in): it is called for IP literals and names alike, for every
    new connection. tests/test_net.py fails when an upgrade stops calling it."""

    async def _resolve_host(self, host, port, traces=None):
        infos = await super()._resolve_host(host, port, traces)
        if not all_public([info["host"] for info in infos]):
            raise PrivateAddressError(host)
        return infos


def refused_private(exc: BaseException) -> bool:
    """The connection was refused by GuardedConnector, not by the network."""
    return isinstance(getattr(exc, "os_error", None), PrivateAddressError)

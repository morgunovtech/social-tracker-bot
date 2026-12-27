"""A link someone else wrote never leads the bot into its own network
(bot/net.py): the judgement of an address, and the connection itself."""

from __future__ import annotations

import ipaddress
import socket

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from bot import net
from bot.monitors import links
from bot.monitors.links import UNCHECKED

PRIVATE = links.Result(UNCHECKED, tech="private address")


def test_public_ip_predicate():
    public = ["93.184.215.14", "1.1.1.1", "2606:4700::1111", "::ffff:93.184.215.14", "64:ff9b::5db8:d70e"]
    internal = ["127.0.0.1", "0.0.0.0", "10.0.0.5", "172.17.0.1", "192.168.1.1", "169.254.169.254",
                "100.100.100.200", "224.0.0.1", "239.255.255.250", "240.0.0.1", "::1", "fd00:ec2::254", "fe80::1", "fec0::2",
                "ff02::1", "::ffff:127.0.0.1", "::ffff:10.0.0.5", "::127.0.0.1",
                "64:ff9b::7f00:1", "64:ff9b::a9fe:a9fe",                      # NAT64: 127.0.0.1, 169.254.169.254
                "2002:7f00:1::1", "2001:0:4136:e378:8000:63bf:80ff:fffe"]     # 6to4 and Teredo around 127.0.0.1
    assert [a for a in public if not net.is_public_ip(ipaddress.ip_address(a))] == []
    assert [a for a in internal if net.is_public_ip(ipaddress.ip_address(a))] == []


def test_one_internal_address_is_enough_to_refuse():
    assert net.all_public(["93.184.215.14", "2606:4700::1111"])
    assert not net.all_public(["93.184.215.14", "10.0.0.5"])
    assert not net.all_public([]) and not net.all_public(["fe80::1%eth0"]) and not net.all_public(["not an address"])


@pytest.fixture
async def internal():
    """A service on the bot's own server that must never be reached."""
    hits: list[str] = []

    async def any_path(request):
        hits.append(request.path)
        return web.Response(text="internal")

    app = web.Application()
    app.router.add_route("*", "/{tail:.*}", any_path)
    async with TestServer(app, host="127.0.0.1") as server:
        yield server.port, hits


@pytest.fixture
def dns(monkeypatch):
    """Names of .test answer from here, one answer after another, the last
    one for good; .asked counts the questions."""
    real = socket.getaddrinfo
    answers: dict[str, list[str]] = {}
    asked: list[str] = []

    def getaddrinfo(host, port, *args, **kwargs):
        if host not in answers:
            return real(host, port, *args, **kwargs)
        asked.append(host)
        queue = answers[host]
        address = queue.pop(0) if len(queue) > 1 else queue[0]
        return [(socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (address, port))]

    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    return answers, asked


async def test_the_guard_hooks_aiohttp(internal, dns):
    """The guard lives in aiohttp's internal _resolve_host (pinned 3.14.5):
    an upgrade that stops calling it, for a literal or for a name, would let
    these requests through."""
    port, hits = internal
    answers, _ = dns
    answers["inside.test"] = ["127.0.0.1"]
    async with aiohttp.ClientSession() as plain, plain.get(f"http://inside.test:{port}/plain") as resp:
        assert resp.status == 200                                            # the server is there to be reached
    async with aiohttp.ClientSession(connector=net.GuardedConnector()) as session:
        for host in ("127.0.0.1", "inside.test", "[::ffff:127.0.0.1]"):
            with pytest.raises(aiohttp.ClientConnectorError) as refused:
                await session.get(f"http://{host}:{port}/guarded")
            assert net.refused_private(refused.value), host
    assert hits == ["/plain"]


async def test_a_name_that_changes_its_answer_gets_nowhere(internal, dns):
    """Public when follow() looks, internal when aiohttp connects."""
    port, hits = internal
    answers, asked = dns
    url = f"http://rebind.test:{port}/x"
    answers["rebind.test"] = ["93.184.215.14", "127.0.0.1"]
    async with aiohttp.ClientSession(connector=net.GuardedConnector()) as session:
        assert await links.follow(session, url) == PRIVATE
    assert asked == ["rebind.test", "rebind.test"] and hits == []            # the check passed; the connection did not


async def test_a_redirect_is_guarded_too(internal, dns, monkeypatch):
    """The second hop changes its answer; the first is a site outside."""
    port, hits = internal
    answers, asked = dns
    answers["rebind.test"] = ["93.184.215.14", "127.0.0.1"]
    answers["outside.test"] = ["127.0.0.2"]                                  # plays a public address below
    real = net.is_public_ip
    monkeypatch.setattr(net, "is_public_ip", lambda ip: str(ip) == "127.0.0.2" or real(ip))

    async def away(request):
        raise web.HTTPFound(f"http://rebind.test:{port}/x")

    connector = net.GuardedConnector()
    original = connector._resolve_host

    async def _resolve_host(host, port_, traces=None):
        infos = await original(host, port_, traces)
        return [{**info, "host": "127.0.0.1"} for info in infos]             # macOS has no 127.0.0.2

    monkeypatch.setattr(connector, "_resolve_host", _resolve_host)
    app = web.Application()
    app.router.add_get("/", away)
    async with TestServer(app, host="127.0.0.1") as outside, aiohttp.ClientSession(connector=connector) as session:
        assert await links.follow(session, f"http://outside.test:{outside.port}/") == PRIVATE
    assert asked.count("rebind.test") == 2 and hits == []


async def test_a_refused_connection_is_still_the_site(dns, monkeypatch):
    """Nobody listens there: the site's failure, not a private address."""
    answers, _ = dns
    answers["down.test"] = ["127.0.0.1"]
    monkeypatch.setattr(net, "is_public_ip", lambda ip: True)
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]                                        # free again below: nobody listens
    async with aiohttp.ClientSession(connector=net.GuardedConnector()) as session:
        result = await links.follow(session, f"http://down.test:{port}/")
    assert (result.state, result.tech) == (links.BROKEN, "connect")

"""🔗 Проверка ссылок (bot/linkcheck/): the address read without opening it,
the four databases' answers, the verdict in the chat, the keys. No request
leaves the test."""

from __future__ import annotations

import base64
import hashlib
import json
import sqlite3
from contextlib import closing
from types import SimpleNamespace

import aiohttp
import pytest

from bot import callbacks as cb
from bot import handlers, i18n, linkcheck, ui
from bot.linkcheck import address as addr
from bot.linkcheck import sources

# --- the address itself -------------------------------------------------------------------

# Google Safe Browsing's own canonicalization examples (its v4/v5 specs).
CANONICAL = {
    "http://host/%25%32%35": "host/%25",
    "http://host/%25%32%35%25%32%35": "host/%25%25",
    "http://host/%2525252525252525": "host/%25",
    "http://%31%36%38%2e%31%38%38%2e%39%39%2e%32%36/%2E%73%65%63%75%72%65/%77%77%77%2E%65%62%61%79%2E%63%6F%6D/":
        "168.188.99.26/.secure/www.ebay.com/",
    "http://3279880203/blah": "195.127.0.11/blah",
    "http://www.google.com/blah/..": "www.google.com/",
    "www.google.com": "www.google.com/",
    "http://www.evil.com/blah#frag": "www.evil.com/blah",
    "http://www.GOOgle.com/": "www.google.com/",
    "http://www.google.com.../": "www.google.com/",
    "http://www.google.com/foo\tbar\rbaz\n2": "www.google.com/foobarbaz2",
    "http://www.google.com/q?r?s": "www.google.com/q?r?s",
    "http://evil.com/foo#bar#baz": "evil.com/foo",
    "http://notrailingslash.com": "notrailingslash.com/",
    "http://www.gotaport.com:1234/": "www.gotaport.com/",
    "http://%20leadingspace.com/": "%20leadingspace.com/",
    "http://host.com/ab%23cd": "host.com/ab%23cd",
    "http://host.com//twoslashes?more//slashes": "host.com/twoslashes?more//slashes",
}


@pytest.mark.parametrize(("url", "want"), CANONICAL.items())
def test_canonicalization_follows_google(url, want):
    host, path, query = addr.canonical(url)
    assert host + path + (f"?{query}" if query is not None else "") == want


def test_expressions_follow_google():
    assert addr.expressions("http://a.b.c/1/2.html?param=1") == [
        "a.b.c/1/2.html?param=1", "a.b.c/1/2.html", "a.b.c/", "a.b.c/1/",
        "b.c/1/2.html?param=1", "b.c/1/2.html", "b.c/", "b.c/1/"]
    assert addr.expressions("http://a.b.c.d.e.f.g/1.html") == [
        "a.b.c.d.e.f.g/1.html", "a.b.c.d.e.f.g/", "c.d.e.f.g/1.html", "c.d.e.f.g/", "d.e.f.g/1.html",
        "d.e.f.g/", "e.f.g/1.html", "e.f.g/", "f.g/1.html", "f.g/"]
    assert addr.expressions("http://1.2.3.4/1/") == ["1.2.3.4/1/", "1.2.3.4/"]


def _kinds(url, shown=None):
    return [(s.level, s.kind) for s in addr.signals(addr.parse(url), shown)]


@pytest.mark.parametrize(("url", "brand"), [
    ("paypa1-secure.com/login", "PayPal"),             # a digit for a letter
    ("https://раураl.com", "PayPal"),                  # Cyrillic letters
    ("https://xn--80ak6aa92e.com", "Apple"),           # «аррӏе», punycode
    ("https://gooogle.com", "Google"),                 # one letter more
    ("https://telegram-premium.org", "Telegram"),      # the brand and a word
    ("https://accounts.google.com.verify-login.ru/x", "Google"),   # the brand as a subdomain
    ("https://paypal.xyz", "PayPal"),                  # the brand in another zone
    ("https://google.top/login", "Google"),            # … of a brand with country sites too (1.25.5)
    ("https://yandex.click/x", "Яндекс"),
    # one letter less; a short word: two letters swapped, one typed twice (1.27.1)
    ("https://tinkof.ru", "Т-Банк"), ("https://gmial.com", "Google"), ("https://appple.com", "Apple"),
])
def test_a_site_dressed_up_as_a_brand(url, brand):
    signal = next(s for s in addr.signals(addr.parse(url)) if s.kind == "lookalike")
    assert signal.level == "orange" and signal.arg("brand") == brand


@pytest.mark.parametrize("url", [
    "https://mail.google.com/mail/u/0/", "https://google.de", "https://youtu.be/x", "https://t.me/channel",
    "https://web.telegram.org", "https://github.com/x", "https://yandex.uz", "https://pineapple.com",
    "https://ozone.com", "https://payment.com", "https://example.com",
    # One letter from a short brand word, and real sites: all read 🟠 until 1.25.5.
    "https://mail.ru/", "https://e.mail.ru/inbox", "https://email.com", "https://avto.ru", "https://stream.com",
    "https://bank.ru", "https://team.com", "https://apply.com", "https://gmails.com", "https://stean.com", "https://paypay.ne.jp", "https://amazon.co.uk",
])
def test_real_and_unrelated_sites_are_not_lookalikes(url):
    assert "lookalike" not in [kind for _, kind in _kinds(url)]


def test_what_the_address_says():
    assert ("orange", "mixed") in _kinds("https://раураl.com")
    assert ("orange", "userinfo") in _kinds("https://google.com@evil.example/x")
    assert ("orange", "ip") in _kinds("http://195.127.0.11/login")
    assert ("info", "shortener") in _kinds("bit.ly/abc")
    assert ("info", "http") not in _kinds("bit.ly/abc")            # no scheme typed: not «http»
    assert ("info", "http") in _kinds("http://example.com")
    assert ("info", "free_hosting") in _kinds("https://login-check.github.io")
    assert ("info", "free_hosting") in _kinds("https://docs.google.com/forms/d/x")
    assert _kinds("javascript:alert(1)") == [("red", "code")]
    assert _kinds("tg://resolve?domain=x") == [("info", "not_web")]
    assert ("orange", "text_mismatch") in _kinds("https://evil.example/x", shown="paypal.com")
    assert "text_mismatch" not in [k for _, k in _kinds("https://evil.example/x", shown="нажми сюда")]
    assert "text_mismatch" not in [k for _, k in _kinds("https://www.paypal.com/x", shown="paypal.com")]
    # A phrase with a dot in it is not an address (🟠 until 1.25.5).
    for phrase in ("Читать на vc.ru", "Версия 1.25 вышла", "т.е. тут"):
        assert "text_mismatch" not in [k for _, k in _kinds("https://vc.ru/a", shown=phrase)], phrase
    assert ("orange", "text_mismatch") in _kinds("https://evil.example/x", shown=" https://paypal.com/signin ")


def test_a_brand_word_in_any_zone_is_not_the_brands_site():
    """«google.top» passed for Google's own site — and for a shared platform,
    which also dropped URLhaus's verdict about it (until 1.25.5)."""
    assert not addr.shared(addr.parse("https://google.top/login"))
    assert not addr.shared(addr.parse("https://yandex.click/x"))
    assert addr.shared(addr.parse("https://google.de/x")) and addr.shared(addr.parse("https://www.amazon.co.uk/x"))


def test_the_site_of_an_address():
    assert addr.site_of("a.b.example.co.uk") == "example.co.uk"
    assert addr.site_of("x.login.github.io") == "login.github.io"
    assert addr.site_of("mail.google.com") == "google.com"
    a = addr.parse("https://user:pw@Пример.рф:8443/путь?a=1#f")
    assert a.host == "xn--e1afmkfd.xn--p1ai" and a.unicode_host == "пример.рф" and a.query == "a=1"
    assert a.bare == "https://xn--e1afmkfd.xn--p1ai/%D0%BF%D1%83%D1%82%D1%8C"


# --- the databases ----------------------------------------------------------------------------

class Resp:
    def __init__(self, status=200, body=None, content_type="application/json", text=None, raw=None):
        self.status = status
        self._body = body
        self._text = text
        self._raw = raw
        self.headers = {"content-type": content_type}

    async def json(self, content_type=None):
        return self._body

    async def read(self):
        if self._raw is not None:
            return self._raw
        return b"" if self._body is None else json.dumps(self._body).encode()

    async def text(self):
        return self._text if self._text is not None else ("" if self._body is None else json.dumps(self._body))

    def release(self):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def __await__(self):
        async def me():
            return self
        return me().__await__()


class Session:
    """Answers by URL prefix; records every request."""

    def __init__(self, routes):
        self.routes = routes
        self.calls: list[dict] = []

    def _answer(self, method, url, **kwargs):
        self.calls.append({"method": method, "url": url, **kwargs})
        for prefix, answer in self.routes.items():
            if url.startswith(prefix):
                answer = answer.pop(0) if isinstance(answer, list) else answer
                if isinstance(answer, Exception):
                    raise answer
                return answer(kwargs) if callable(answer) else answer
        raise AssertionError(f"unexpected request {url}")

    def get(self, url, **kwargs):
        return self._answer("GET", url, **kwargs)

    def post(self, url, **kwargs):
        return self._answer("POST", url, **kwargs)


@pytest.fixture(autouse=True)
def _fresh_google_cache():
    sources._GOOGLE_CACHE.clear()


def _pb_varint(n: int) -> bytes:
    out = bytearray()
    while True:
        byte, n = n & 0x7F, n >> 7
        out.append(byte | (0x80 if n else 0))
        if not n:
            return bytes(out)


def _pb(number: int, value) -> bytes:
    """One field: an int as a varint, bytes length-delimited."""
    if isinstance(value, int):
        return _pb_varint(number << 3) + _pb_varint(value)
    return _pb_varint(number << 3 | 2) + _pb_varint(len(value)) + value


THREAT_NUMBER = {"MALWARE": 1, "SOCIAL_ENGINEERING": 2, "UNWANTED_SOFTWARE": 3,
                 "POTENTIALLY_HARMFUL_APPLICATION": 4, "SOMETHING_NEW": 9}
ATTRIBUTE_NUMBER = {"CANARY": 1, "FRAME_ONLY": 2, "SOMETHING_NEW": 7}


def _google_listing(url, threat="SOCIAL_ENGINEERING", attributes=(), as_json=False):
    """Google's answer listing url, as hashes:search sends it: protobuf
    (google/security/safebrowsing/v5/safebrowsing.proto)."""
    full = hashlib.sha256(addr.expressions(url)[0].encode()).digest()

    def answer(kwargs):
        asked = [v for k, v in kwargs["params"] if k == "hashPrefixes"]
        assert base64.b64encode(full[:4]).decode().rstrip("=") in asked
        if as_json:
            detail = {"threatType": threat, **({"attributes": list(attributes)} if attributes else {})}
            return Resp(body={"fullHashes": [{"fullHash": base64.b64encode(full).decode(),
                                              "fullHashDetails": [detail]}], "cacheDuration": "300s"})
        detail = _pb(1, THREAT_NUMBER[threat])
        if attributes:                                     # packed, as proto3 sends a repeated enum
            detail += _pb(2, b"".join(_pb_varint(ATTRIBUTE_NUMBER[a]) for a in attributes))
        entry = _pb(1, full) + _pb(2, detail)
        return Resp(raw=_pb(1, entry) + _pb(2, _pb(1, 300)), content_type="application/x-protobuf")
    return answer


# Google's own answer to a wrong key (protobuf google.rpc.Status), as it came on 2026-12-01.
GOOGLE_BAD_KEY = bytes.fromhex(
    "0803122f415049206b6579206e6f742076616c69642e20506c65617365207061737320612076616c696420415049206b65792e1a75"
    "0a28747970652e676f6f676c65617069732e636f6d2f676f6f676c652e7270632e4572726f72496e666f12490a0f4150495f4b45"
    "595f494e56414c4944120e676f6f676c65617069732e636f6d1a260a0773657276696365121b7361666562726f7773696e672e67"
    "6f6f676c65617069732e636f6d1a6b0a2f747970652e676f6f676c65617069732e636f6d2f676f6f676c652e7270632e4c6f6361"
    "6c697a65644d65737361676512380a05656e2d5553122f415049206b6579206e6f742076616c69642e20506c6561736520706173"
    "7320612076616c696420415049206b65792e")


async def test_google_gets_only_hash_prefixes():
    a = addr.parse("https://evil.example/login?user=me@x.io")
    session = Session({sources.GOOGLE_URL: _google_listing(a.lookup)})
    answer = await sources.google(session, "k", a)
    assert answer.state == "listed" and answer.threats == ("phishing",)
    params = session.calls[0]["params"]
    assert ("key", "k") in params and not any(k == "$alt" for k, _ in params)   # JSON is refused for a real key
    assert not any("evil" in str(v) or "me@x.io" in str(v) for _, v in params)
    assert all(len(base64.b64decode(v + "==")) == 4 for k, v in params if k == "hashPrefixes")
    # Cached for its duration: no second request.
    assert (await sources.google(session, "k", a)).state == "listed" and len(session.calls) == 1


async def test_google_disregards_what_it_must():
    a = addr.parse("https://evil.example/")
    for attributes in (("CANARY",), ("FRAME_ONLY",), ("SOMETHING_NEW",)):
        sources._GOOGLE_CACHE.clear()
        session = Session({sources.GOOGLE_URL: _google_listing(a.lookup, attributes=attributes)})
        assert (await sources.google(session, "k", a)).state == "clean"
    sources._GOOGLE_CACHE.clear()
    session = Session({sources.GOOGLE_URL: _google_listing(a.lookup, threat="SOMETHING_NEW")})
    assert (await sources.google(session, "k", a)).state == "clean"
    sources._GOOGLE_CACHE.clear()
    session = Session({sources.GOOGLE_URL: Resp(raw=b"", content_type="application/x-protobuf")})
    assert (await sources.google(session, "k", a)).state == "clean"      # nothing listed: an empty message
    sources._GOOGLE_CACHE.clear()
    session = Session({sources.GOOGLE_URL: _google_listing(a.lookup, threat="MALWARE", as_json=True)})
    assert (await sources.google(session, "k", a)).threats == ("malware",)   # JSON, should Google send it


async def test_google_failures_are_named():
    a = addr.parse("https://example.com/")
    cases = [
        (Resp(403, {"error": {"status": "PERMISSION_DENIED", "details": [{"reason": "SERVICE_DISABLED"}]}}), "disabled"),
        (Resp(400, {"error": {"message": "API key not valid. Please pass a valid API key."}}), "key_invalid"),
        (Resp(400, {"error": {"code": 400, "status": "INVALID_ARGUMENT", "details": [
            {"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": "API_KEY_INVALID"}]}}), "key_invalid"),
        (Resp(403, {"error": {"status": "PERMISSION_DENIED", "details": [
            {"reason": "API_KEY_SERVICE_BLOCKED"}]}}), "key_blocked"),
        (Resp(403, {"error": {"status": "PERMISSION_DENIED", "details": [
            {"reason": "API_KEY_IP_ADDRESS_BLOCKED"}]}}), "key_restricted"),
        (Resp(403, {"error": {"status": "PERMISSION_DENIED", "details": [{"reason": "ACCESS_DENIED"}]}}), "key"),
        (Resp(400, raw=GOOGLE_BAD_KEY, content_type="application/x-protobuf"), "key_invalid"),
        (Resp(400, raw=b"\x12\x1bUnsupported Output Format", content_type="application/x-protobuf"), "http:400"),
        (Resp(429, {}), "limit"),
        (Resp(200, raw=b"\x0a\xff\xff", content_type="application/x-protobuf"), "format"),
        (aiohttp.ClientConnectionError(), "connect"),
    ]
    for answer, code in cases:
        sources._GOOGLE_CACHE.clear()
        result = await sources._guard("google", sources.google(Session({sources.GOOGLE_URL: answer}), "k", a))
        assert (result.state, result.error) == ("failed", code)


def test_a_refusal_says_what_to_change():
    assert linkcheck.reason("key_invalid").startswith("Google не знает такого ключа — он скопирован не целиком")
    assert "«API restrictions»" in linkcheck.reason("key_blocked")
    assert "«None»" in linkcheck.reason("key_restricted")
    assert linkcheck.reason("http:500") == "ответил ошибкой"


async def test_yandex_gets_the_address_without_its_query():
    a = addr.parse("https://evil.example/login?token=secret#x")
    session = Session({sources.YANDEX_URL: Resp(body={"matches": [{"threatType": "SOCIAL_ENGINEERING"}]})})
    answer = await sources.yandex(session, "k", a)
    assert answer.state == "listed" and answer.threats == ("phishing",)
    sent = session.calls[0]["json"]["threatInfo"]["threatEntries"]
    assert sent == [{"url": "https://evil.example/login"}] and session.calls[0]["params"] == {"key": "k"}
    assert (await sources.yandex(Session({sources.YANDEX_URL: Resp(text="")}), "k", a)).state == "clean"
    # A platform list it does not take: once more with the documented one.
    session = Session({sources.YANDEX_URL: [Resp(400, {}), Resp(text="{}")]})
    assert (await sources.yandex(session, "k", a)).state == "clean"
    assert session.calls[1]["json"]["threatInfo"]["platformTypes"] == ["WINDOWS"]


async def test_urlhaus_gets_only_the_host():
    a = addr.parse("https://files.example/payload.exe?x=1")
    hit = {"query_status": "ok", "urls": [{"url": "http://files.example/payload.exe", "url_status": "online"}],
           "blacklists": {"spamhaus_dbl": "not listed"}}
    session = Session({sources.URLHAUS_URL: Resp(body=hit)})
    answer = await sources.urlhaus(session, "k", a)
    assert answer.state == "listed" and answer.threats == ("malware",)
    assert session.calls[0]["data"] == {"host": "files.example"} and session.calls[0]["headers"]["Auth-Key"] == "k"
    other = {**hit, "urls": [{"url": "http://files.example/other.exe", "url_status": "online"}]}
    answer = await sources.urlhaus(Session({sources.URLHAUS_URL: Resp(body=other)}), "k", a)
    assert answer.state == "suspicious" and answer.detail["online"] == 1
    dbl = {"query_status": "ok", "urls": [], "blacklists": {"spamhaus_dbl": "phishing_domain"}}
    assert (await sources.urlhaus(Session({sources.URLHAUS_URL: Resp(body=dbl)}), "k", a)).state == "listed"
    none = {"query_status": "no_results"}
    assert (await sources.urlhaus(Session({sources.URLHAUS_URL: Resp(body=none)}), "k", a)).state == "clean"


async def test_urlhaus_on_a_platform_counts_only_the_exact_link():
    """github.com answered with 100 malware files of others; the owner's own
    GitHub link read 🟠 (1.25.3)."""
    others = {"query_status": "ok", "blacklists": {"spamhaus_dbl": "not listed"},
              "urls": [{"url": f"https://github.com/x{i}/y/raw/main/a.exe", "url_status": "online"} for i in range(100)]}
    for url in ("https://github.com/morgunovtech", "https://raw.githubusercontent.com/a/b/main/c",
                "https://drive.google.com/file/d/x", "https://www.dropbox.com/s/x"):
        answer = await sources.urlhaus(Session({sources.URLHAUS_URL: Resp(body=others)}), "k", addr.parse(url))
        assert answer.state == "clean", url
    hit = await sources.urlhaus(Session({sources.URLHAUS_URL: Resp(body=others)}), "k",
                                addr.parse("https://github.com/x7/y/raw/main/a.exe"))
    assert hit.state == "listed"
    small = {**others, "urls": others["urls"][:3]}
    answer = await sources.urlhaus(Session({sources.URLHAUS_URL: Resp(body=small)}), "k", addr.parse("https://shop.example/"))
    assert answer.state == "suspicious"


async def test_virustotal_gets_only_the_domain():
    a = addr.parse("https://login.evil.example/x?y=1")
    body = {"data": {"attributes": {"last_analysis_stats": {"malicious": 7, "suspicious": 1, "harmless": 60,
                                                             "undetected": 26}, "creation_date": 1700000000}}}
    session = Session({"https://www.virustotal.com/api/v3/domains/": Resp(body=body)})
    answer = await sources.virustotal(session, "k", a)
    assert session.calls[0]["url"].endswith("/domains/evil.example") and session.calls[0]["headers"]["x-apikey"] == "k"
    assert answer.state == "listed" and answer.detail["malicious"] == 7 and answer.detail["total"] == 94
    one = {"data": {"attributes": {"last_analysis_stats": {"malicious": 1, "harmless": 90}}}}
    assert (await sources.virustotal(Session({"https://www.virustotal.com": Resp(body=one)}), "k", a)).state \
        == "suspicious"
    assert (await sources.virustotal(Session({"https://www.virustotal.com": Resp(404, {})}), "k", a)).state == "clean"


async def test_virustotal_on_a_platform_does_not_judge_the_link():
    """The domain's verdict on a file host is about others' uploads: every
    link there read 🔴 (until 1.25.5; URLhaus — 1.25.3)."""
    body = {"data": {"attributes": {"last_analysis_stats": {"malicious": 5, "harmless": 60}}}}
    for url in ("https://files.catbox.moe/abc.png", "https://www.mediafire.com/file/x", "https://github.com/a/b"):
        answer = await sources.virustotal(Session({"https://www.virustotal.com": Resp(body=body)}), "k", addr.parse(url))
        assert answer.state == "clean" and answer.detail["malicious"] == 5, url


async def test_rdap_says_when_the_domain_was_born():
    a = addr.parse("https://shop.example.com/x")
    body = {"events": [{"eventAction": "registration", "eventDate": "2026-11-28T10:00:00Z"}]}
    session = Session({"https://rdap.org/domain/": Resp(body=body)})
    answer = await sources.rdap(session, a)
    assert session.calls[0]["url"] == "https://rdap.org/domain/example.com"
    assert answer.detail["created"].year == 2026
    assert (await sources.rdap(Session({"https://rdap.org": Resp(404, {})}), a)).state == "skipped"


async def test_a_key_is_tried_before_it_is_kept():
    ok = Session({"https://www.virustotal.com": Resp(body={"data": {"attributes": {}}})})
    assert await sources.try_key(ok, "virustotal", " k ") is None
    assert ok.calls[0]["headers"]["x-apikey"] == "k"
    bad = Session({"https://www.virustotal.com": Resp(401, {})})
    assert await sources.try_key(bad, "virustotal", "k") == "key"
    probe = Session({sources.GOOGLE_URL: _google_listing("https://testsafebrowsing.appspot.com/s/phishing.html")})
    assert await sources.try_key(probe, "google", "k") is None
    sources._GOOGLE_CACHE.clear()
    assert await sources.try_key(Session({sources.GOOGLE_URL: Resp(raw=b"\x0a\x05", content_type="x/y")}),
                                 "google", "k") == "format"


# --- the verdict --------------------------------------------------------------------------

@pytest.fixture
def no_network(monkeypatch):
    """ask_all without a network: .answers by source, RDAP unknown."""
    state = SimpleNamespace(answers={}, asked=[])

    async def ask_all(session, keys, address):
        state.asked.append(sorted(keys))
        out = [state.answers.get(name, sources.Answer(name, "clean")) for name in sources.SOURCES if keys.get(name)]
        return out + [state.answers.get("rdap", sources.Answer("rdap", "skipped"))]

    monkeypatch.setattr(sources, "ask_all", ask_all)
    return state


async def test_without_keys_only_the_address_speaks(db, no_network):
    report = await linkcheck.check(db, addr.parse("https://github.com/x"), session=object())
    text = linkcheck.render(report)
    assert report.level == "address" and text.startswith("ℹ️ В самом адресе ничего подозрительного\nСайт: github[.]com")
    assert "Баз не подключено — проверил только сам адрес." in text and text.endswith("Саму ссылку я не открывал.")


async def test_a_listed_link_is_red_and_says_who_listed_it(db, no_network):
    await db.set_setting(linkcheck.KEYS["google"], "g")
    await db.set_setting(linkcheck.KEYS["yandex"], "y")
    no_network.answers["google"] = sources.Answer("google", "listed", ("phishing",))
    report = await linkcheck.check(db, addr.parse("https://paypa1-secure.com/login"), session=object())
    text = linkcheck.render(report)
    assert report.level == "red"
    assert text.startswith("🔴 Опасная ссылка — не открывай\nСайт: paypa1-secure[.]com\n• Google Safe Browsing: "
                           "подозревается фишинг")
    assert "• Адрес выдаёт себя за PayPal, но это другой сайт. Настоящий — paypal[.]com." in text
    assert "Базы: Google Safe Browsing, Проверено Яндексом." in text
    assert "Google не гарантирует их полноту и точность" in text


async def test_a_clean_link_is_never_called_safe(db, no_network):
    await db.set_setting(linkcheck.KEYS["urlhaus"], "u")
    from datetime import timedelta

    from bot.db import utcnow
    no_network.answers["rdap"] = sources.Answer("rdap", "clean", (), {"created": utcnow() - timedelta(days=4000)})
    text = linkcheck.render(await linkcheck.check(db, addr.parse("https://github.com/"), session=object()))
    assert text.startswith("✅ В базах опасных сайтов не найдено\nСайт: github[.]com · домену 10 лет")
    assert "Это не гарантия" in text and "Google не гарантирует" not in text


async def test_a_fresh_domain_and_a_silent_database(db, no_network):
    from datetime import timedelta

    from bot.db import utcnow
    await db.set_setting(linkcheck.KEYS["virustotal"], "v")
    no_network.answers["virustotal"] = sources.Answer("virustotal", "failed", error="limit")
    no_network.answers["rdap"] = sources.Answer("rdap", "clean", (), {"created": utcnow() - timedelta(days=3)})
    report = await linkcheck.check(db, addr.parse("https://new-shop.example/"), session=object())
    text = linkcheck.render(report)
    assert report.level == "orange"
    assert "• Домен зарегистрирован 3 дня назад" in text and "⚠️ Не ответили: VirusTotal (лимит запросов)." in text


async def test_a_shortener_is_not_green(db, no_network):
    await db.set_setting(linkcheck.KEYS["google"], "g")
    text = linkcheck.render(await linkcheck.check(db, addr.parse("https://bit.ly/abc"), session=object()))
    assert text.startswith("ℹ️ Куда ведёт ссылка, не видно — она сокращённая")
    assert "Попроси у того, кто прислал, полную ссылку" in text


# --- in the chat ----------------------------------------------------------------------------

class Entity:
    """A MessageEntity: hashable, as Telegram's are."""

    def __init__(self, kind, url=None):
        self.type = kind
        self.url = url


class LinkMessage:
    """A message with links: Telegram's entities, text links and URL buttons."""

    def __init__(self, text="", urls=(), text_links=(), buttons=()):
        self.text = text
        self.caption = None
        self.replies: list[str] = []
        self.previews: list = []
        self.deleted = False
        self._entities = {Entity("url"): u for u in urls}
        self._entities |= {Entity("text_link", u): shown for u, shown in text_links}
        self.reply_markup = SimpleNamespace(inline_keyboard=[[SimpleNamespace(url=u, text=s) for u, s in buttons]])

    def parse_entities(self, types):
        return self._entities

    def parse_caption_entities(self, types):
        return {}

    async def reply_text(self, text, **kwargs):
        self.replies.append(text)
        return SimpleNamespace(edit_text=self._edit)

    async def _edit(self, text, **kwargs):
        self.replies.append(text)
        self.previews.append(kwargs.get("link_preview_options"))

    async def delete(self):
        self.deleted = True


def test_links_of_a_message():
    message = LinkMessage(urls=["https://a.example/x"], text_links=[("https://evil.example", "paypal.com")],
                          buttons=[("https://b.example", "Забрать приз"), ("https://a.example/x", "dup")])
    assert linkcheck.links_of(message) == [("https://a.example/x", None), ("https://evil.example", "paypal.com"),
                                           ("https://b.example", "Забрать приз")]


async def test_a_link_sent_to_the_bot_is_checked_without_a_preview(make_update, make_context, no_network):
    update = make_update(text="https://раураl.com/login")
    update.message = LinkMessage("https://раураl.com/login", urls=["https://раураl.com/login"])
    await handlers.on_unknown_text(update, make_context())
    assert update.message.replies[0].startswith("⏳ Проверяю")
    assert update.message.replies[1].startswith("🟠 Подозрительная ссылка") and "раураl[.]com" in update.message.replies[1]
    assert update.message.previews[0].is_disabled


async def test_text_without_a_link_is_still_not_understood(make_update, make_context):
    update = make_update(text="привет")
    update.message = LinkMessage("привет")
    await handlers.on_unknown_text(update, make_context())
    assert update.message.replies[0] == handlers.t(handlers.NOT_UNDERSTOOD)


async def test_a_stranger_gets_no_check(make_update, make_context, no_network):
    from tests.conftest import STRANGER_ID

    update = make_update(user_id=STRANGER_ID, text="https://example.com")
    update.message = LinkMessage("https://example.com", urls=["https://example.com"])
    await handlers.on_unknown_text(update, make_context())
    assert no_network.asked == [] and not any("Проверяю" in r for r in update.message.replies)


async def test_the_screen_the_step_and_the_keys(make_update, make_context, db, config, monkeypatch, no_network):
    screen = await ui.linkcheck_screen(db, config)
    assert "➖ Google Safe Browsing — уходит не ссылка, а 4 байта её хеша" in screen.text
    assert "docs/connect/linkcheck.md" in screen.text and f"{cb.LINKCHECK}:off" not in str(screen.keyboard)
    answers = ["key", None]

    async def try_key(session, source, key):
        return answers.pop(0)

    monkeypatch.setattr(sources, "try_key", try_key)
    context = make_context()
    update = make_update(callback=cb.LC_KEYS["virustotal"])
    assert await handlers.input_conv_start(update, context) == handlers.AWAITING_INPUT
    update = make_update(text="bad")
    assert await handlers.input_conv_value(update, context) == handlers.AWAITING_INPUT
    assert update.message.deleted and await db.get_setting(linkcheck.KEYS["virustotal"]) is None
    assert any("❌ VirusTotal не принял ключ: ключ не подходит" in s for s in update.effective_chat.sent)
    update = make_update(text=" good ")
    await handlers.input_conv_value(update, context)
    assert await db.get_setting(linkcheck.KEYS["virustotal"]) == "good"
    assert any("✅ VirusTotal подключён" in s for s in update.effective_chat.sent)
    screen = await ui.linkcheck_screen(db, config)
    assert "✅ VirusTotal" in screen.text and f"{cb.LINKCHECK}:off:virustotal" in str(screen.keyboard)
    # «🔗 Проверить ссылку»: a message without a link keeps the step open.
    update = make_update(callback=cb.LC_URL)
    await handlers.input_conv_start(update, context)
    update = make_update(text="нет ссылки")
    update.message = LinkMessage("нет ссылки")
    assert await handlers.input_conv_value(update, context) == handlers.AWAITING_INPUT
    update = make_update(text="example.com")
    update.message = LinkMessage("example.com")
    await handlers.input_conv_value(update, context)
    assert any(r.startswith("✅ В базах опасных сайтов не найдено") for r in update.message.replies)
    # ⏏ removes a key.
    update = make_update(callback=f"{cb.LINKCHECK}:off:virustotal")
    await handlers.on_callback(update, context)
    assert not await db.get_setting(linkcheck.KEYS["virustotal"])
    assert update.callback_query.edits[-1].startswith("Ключ VirusTotal убран.")


async def test_the_verdict_and_the_screen_in_english(db, config, no_network):
    i18n.set_language("en")
    try:
        screen = await ui.linkcheck_screen(db, config)
        text = linkcheck.render(await linkcheck.check(db, addr.parse("https://раураl.com"), session=object()))
    finally:
        i18n.set_language("ru")
    assert "docs/connect/linkcheck.en.md" in screen.text
    assert text.startswith("🟠 Suspicious link") and "poses as PayPal" in text
    for line in (screen.text + "\n" + text).splitlines():
        assert "раураl" in line or not any("а" <= ch <= "я" for ch in line.lower()), line


async def test_the_keys_never_leave_in_a_backup(db, tmp_path):
    for setting in linkcheck.KEYS.values():
        await db.set_setting(setting, "secret")
    path = str(tmp_path / "copy.db")
    await db.snapshot_without_secrets(path)
    with closing(sqlite3.connect(path)) as conn, conn:
        assert conn.execute("SELECT COUNT(*) FROM settings WHERE key LIKE 'lc_%_key'").fetchone()[0] == 0

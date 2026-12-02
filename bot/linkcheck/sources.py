"""The databases a link is asked about, each with the owner's own key, and
what each one gets — never more than it needs:

• Google Safe Browsing (v5 hashes:search, answers in protobuf only): four-byte
  prefixes of the SHA-256 of the address's expressions — not the address.
• Yandex Safe Browsing (v4 threatMatches:find): the address without its query
  and fragment (where a sign-in token or an e-mail sits). Yandex's terms ask
  for «Проверено Яндексом» by its answer and allow it to keep what it is sent.
• URLhaus (abuse.ch): the host only; whether the exact link is among its
  malware links is compared here.
• VirusTotal (v3 domain report): the domain only — VirusTotal adds whatever it
  is asked about to its dataset, so the link itself never goes there.
• RDAP (rdap.org, no key): the domain only, for its registration date.

Each answers within TIMEOUT or counts as «did not answer»; none raises."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import re
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime

import aiohttp

from bot import __version__
from bot.linkcheck.address import Address, expressions, shared

logger = logging.getLogger(__name__)

TIMEOUT = aiohttp.ClientTimeout(total=10)
USER_AGENT = "SocialTracker (+https://github.com/morgunovtech/social-tracker-bot)"

GOOGLE_URL = "https://safebrowsing.googleapis.com/v5/hashes:search"
YANDEX_URL = "https://sba.yandex.net/v4/threatMatches:find"
URLHAUS_URL = "https://urlhaus-api.abuse.ch/v1/host/"
VIRUSTOTAL_URL = "https://www.virustotal.com/api/v3/domains/{domain}"
RDAP_URL = "https://rdap.org/domain/{domain}"

# Google's and Yandex's threat types → one word of ours.
THREATS = {
    "MALWARE": "malware",
    "SOCIAL_ENGINEERING": "phishing",
    "UNWANTED_SOFTWARE": "unwanted",
    "POTENTIALLY_HARMFUL_APPLICATION": "harmful_app",
}
# A Google detail with an attribute we don't know, or one not meant for a
# page opened on its own (CANARY, FRAME_ONLY), is disregarded (its v5 spec).
_ATTRIBUTES_OK = frozenset({"THREAT_ATTRIBUTE_UNSPECIFIED"})
# Spamhaus DBL, as URLhaus passes it on.
DBL_RED = frozenset({"phishing_domain", "botnet_cc_domain", "spammer_domain"})
DBL_ORANGE = frozenset({"abused_legit_phishing", "abused_legit_malware", "abused_legit_botnetcc",
                        "abused_legit_spam", "abused_redirector"})


@dataclass
class Answer:
    source: str                      # "google", "yandex", "urlhaus", "virustotal", "rdap"
    state: str                       # "listed", "suspicious", "clean", "failed", "skipped"
    threats: tuple[str, ...] = ()    # "phishing", "malware", "unwanted", "harmful_app", "malware_host"
    detail: dict = field(default_factory=dict)
    error: str = ""                  # "key", "disabled", "limit", "connect", "format", "http:<status>"


class _Failed(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _status_error(status: int) -> str:
    if status in (401, 403):
        return "key"
    if status == 429:
        return "limit"
    return f"http:{status}"


async def _guard(source: str, call) -> Answer:
    try:
        return await call
    except _Failed as e:
        logger.warning("Link check: %s did not answer: %s", source, e.code)
        return Answer(source, "failed", error=e.code)
    except (aiohttp.ClientError, TimeoutError, OSError):
        return Answer(source, "failed", error="connect")
    except Exception:
        logger.exception("Link check: %s failed", source)
        return Answer(source, "failed", error="format")


# --- Google Safe Browsing v5 ---------------------------------------------------------------

# prefix → (expires at, the full hashes and their threats Google returned for it)
_GOOGLE_CACHE: dict[bytes, tuple[float, list[tuple[bytes, tuple[str, ...]]]]] = {}


def _b64(raw: str) -> bytes:
    raw = raw.strip()
    return base64.b64decode(raw.replace("-", "+").replace("_", "/") + "=" * (-len(raw) % 4))


def _seconds(duration: str | None) -> float:
    try:
        return min(float(str(duration or "0s").rstrip("s")), 24 * 3600.0)
    except ValueError:
        return 0.0


# --- protobuf: hashes:search answers only in it ----------------------------------------------
# «$alt=json» is refused with «Unsupported Output Format» once the key is valid
# (an invalid key's error still comes as JSON — which is how 1.25.0 shipped
# asking for JSON; the owner's real key found it, 2026-12-01). A few lines
# read the wire format; the field numbers are those of
# google/security/safebrowsing/v5/safebrowsing.proto (googleapis).
_THREAT_NUMBERS = {1: "MALWARE", 2: "SOCIAL_ENGINEERING", 3: "UNWANTED_SOFTWARE", 4: "POTENTIALLY_HARMFUL_APPLICATION"}
_ATTRIBUTE_NUMBERS = {0: "THREAT_ATTRIBUTE_UNSPECIFIED", 1: "CANARY", 2: "FRAME_ONLY"}


def _varint(buf: bytes, i: int) -> tuple[int, int]:
    value = shift = 0
    while True:
        byte = buf[i]
        i += 1
        value |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return value, i
        shift += 7
        if shift > 63:
            raise ValueError("varint too long")


def _fields(buf: bytes) -> list[tuple[int, int, object]]:
    """(field number, wire type, value) of one protobuf message."""
    out: list[tuple[int, int, object]] = []
    i = 0
    while i < len(buf):
        key, i = _varint(buf, i)
        number, wire = key >> 3, key & 7
        if wire == 0:
            value, i = _varint(buf, i)
        elif wire == 2:
            size, i = _varint(buf, i)
            value, i = buf[i:i + size], i + size
        elif wire in (1, 5):
            size = 8 if wire == 1 else 4
            value, i = buf[i:i + size], i + size
        else:
            raise ValueError(f"wire type {wire}")
        if i > len(buf):
            raise ValueError("truncated")
        out.append((number, wire, value))
    return out


def _numbers(wire: int, value) -> list[int]:
    """A repeated enum: one varint, or packed ones."""
    if wire == 0:
        return [value]
    found, i = [], 0
    while i < len(value):
        n, i = _varint(value, i)
        found.append(n)
    return found


def _search_response(raw: bytes) -> dict:
    """SearchHashesResponse → the shape of its JSON form, which the rest reads."""
    hashes, seconds = [], 0.0
    for number, wire, value in _fields(raw):
        if number == 1 and wire == 2:                       # FullHash full_hashes = 1
            entry: dict = {"fullHash": b"", "fullHashDetails": []}
            for n2, w2, v2 in _fields(value):
                if n2 == 1 and w2 == 2:                     # bytes full_hash = 1
                    entry["fullHash"] = bytes(v2)
                elif n2 == 2 and w2 == 2:                   # FullHashDetail full_hash_details = 2
                    detail: dict = {"threatType": None, "attributes": []}
                    for n3, w3, v3 in _fields(v2):
                        if n3 == 1 and w3 == 0:             # ThreatType threat_type = 1
                            detail["threatType"] = _THREAT_NUMBERS.get(v3, f"UNKNOWN_{v3}")
                        elif n3 == 2:                       # repeated ThreatAttribute attributes = 2
                            detail["attributes"] += [_ATTRIBUTE_NUMBERS.get(a, f"UNKNOWN_{a}")
                                                     for a in _numbers(w3, v3)]
                    entry["fullHashDetails"].append(detail)
            hashes.append(entry)
        elif number == 2 and wire == 2:                     # Duration cache_duration = 2
            for n2, w2, v2 in _fields(value):
                if n2 == 1 and w2 == 0:
                    seconds += v2
                elif n2 == 2 and w2 == 0:
                    seconds += v2 / 1e9
    return {"fullHashes": hashes, "cacheDuration": f"{seconds}s"}


def _google_details(entry: dict) -> tuple[str, ...]:
    found = []
    for detail in entry.get("fullHashDetails") or []:
        kind = detail.get("threatType")
        attributes = detail.get("attributes") or []
        if kind not in THREATS or any(a not in _ATTRIBUTES_OK for a in attributes):
            continue
        found.append(THREATS[kind])
    return tuple(dict.fromkeys(found))


async def google(session: aiohttp.ClientSession, key: str, address: Address) -> Answer:
    hashes = {hashlib.sha256(e.encode("latin-1")).digest() for e in expressions(address.lookup)}
    prefixes = sorted({h[:4] for h in hashes})
    now = time.monotonic()
    ask = [p for p in prefixes if _GOOGLE_CACHE.get(p, (0.0, []))[0] <= now]
    if ask:
        params = [("key", key)]
        params += [("hashPrefixes", base64.b64encode(p).decode("ascii").rstrip("=")) for p in ask]
        async with session.get(GOOGLE_URL, params=params, timeout=TIMEOUT,
                               headers={"user-agent": USER_AGENT}) as resp:
            if resp.status != 200:
                raise _Failed(await _google_error(resp))
            raw = await resp.read()
            json_answer = "json" in resp.headers.get("content-type", "")
        try:
            body = (json.loads(raw or b"{}") or {}) if json_answer else _search_response(raw)
        except (ValueError, IndexError) as e:
            raise _Failed("format") from e
        expires = now + _seconds(body.get("cacheDuration"))
        fresh: dict[bytes, list[tuple[bytes, tuple[str, ...]]]] = {p: [] for p in ask}
        for entry in body.get("fullHashes") or []:
            full = entry.get("fullHash") or b""
            full = full if isinstance(full, bytes) else _b64(full)
            if full[:4] in fresh:
                fresh[full[:4]].append((full, _google_details(entry)))
        for prefix, entries in fresh.items():
            _GOOGLE_CACHE[prefix] = (expires, entries)
    threats: list[str] = []
    for prefix in prefixes:
        for full, kinds in _GOOGLE_CACHE.get(prefix, (0.0, []))[1]:
            if full in hashes:
                threats += kinds
    threats = list(dict.fromkeys(threats))
    return Answer("google", "listed" if threats else "clean", tuple(threats))


# google.rpc.ErrorInfo reasons → ours: each says what to change (1.25.1 — until
# then every refusal read «ключ не подходит», and a fresh key the owner sent
# did not say why).
_GOOGLE_REASONS = {
    "API_KEY_INVALID": "key_invalid",
    "API_KEY_SERVICE_BLOCKED": "key_blocked",
    "API_KEY_HTTP_REFERRER_BLOCKED": "key_restricted",
    "API_KEY_IP_ADDRESS_BLOCKED": "key_restricted",
    "API_KEY_ANDROID_APP_BLOCKED": "key_restricted",
    "API_KEY_IOS_APP_BLOCKED": "key_restricted",
    "API_KEY_EXPIRED": "key_expired",
    "SERVICE_DISABLED": "disabled",
    "RATE_LIMIT_EXCEEDED": "limit",
    "RESOURCE_EXHAUSTED": "limit",
}


async def _google_error(resp: aiohttp.ClientResponse) -> str:
    """Why Google refused, from its error body (google.rpc.Status with an
    ErrorInfo; JSON or protobuf), logged — the body names no key."""
    try:
        raw = await resp.read()
    except Exception:
        raw = b""
    try:
        body = json.loads(raw)
    except ValueError:
        body = None
    if isinstance(body, dict):
        error = body.get("error") if isinstance(body.get("error"), dict) else {}
        reasons = [str(d.get("reason")) for d in error.get("details") or []
                   if isinstance(d, dict) and d.get("reason")]
    else:                                     # protobuf: the reason and the message are plain text in it
        text = raw.decode("utf-8", "replace")
        reasons = [r for r in re.findall(r"[A-Z][A-Z0-9_]{5,}", text) if "_" in r]
        phrases = re.findall(r"[ -~]{12,}", text)
        error = {"message": max(phrases, key=len) if phrases else ""}
    logger.warning("Google Safe Browsing refused: HTTP %s %s %s", resp.status, error.get("status", ""),
                   ",".join(reasons) or str(error.get("message", ""))[:120])
    for found in reasons:
        if found in _GOOGLE_REASONS:
            return _GOOGLE_REASONS[found]
    message = str(error.get("message", ""))
    if "has not been used in project" in message or "is disabled" in message:
        return "disabled"
    if "API key not valid" in message:
        return "key_invalid"
    if resp.status in (401, 403):
        return "key"
    return _status_error(resp.status)


# --- Yandex Safe Browsing ---------------------------------------------------------------------

async def yandex(session: aiohttp.ClientSession, key: str, address: Address) -> Answer:
    async def ask(platforms: list[str]) -> aiohttp.ClientResponse:
        body = {
            "client": {"clientId": "socialtracker", "clientVersion": __version__},
            "threatInfo": {
                "threatTypes": ["MALWARE", "SOCIAL_ENGINEERING", "UNWANTED_SOFTWARE"],
                "platformTypes": platforms,
                "threatEntryTypes": ["URL"],
                "threatEntries": [{"url": address.bare}],
            },
        }
        return await session.post(YANDEX_URL, params={"key": key}, json=body, timeout=TIMEOUT,
                                  headers={"user-agent": USER_AGENT})

    resp = await ask(["ANY_PLATFORM"])
    if resp.status == 400:          # the platform list its v4 may not take: once more with its documented one
        resp.release()
        resp = await ask(["WINDOWS"])
    async with resp:
        if resp.status != 200:
            raise _Failed(_status_error(resp.status))
        text = (await resp.text()).strip()
    if not text or text == "{}":
        return Answer("yandex", "clean")
    try:
        body = json.loads(text)
    except ValueError as e:
        raise _Failed("format") from e
    threats = [THREATS.get(m.get("threatType", ""), "phishing") for m in body.get("matches") or []]
    threats = list(dict.fromkeys(threats))
    return Answer("yandex", "listed" if threats else "clean", tuple(threats))


# --- URLhaus ------------------------------------------------------------------------------------

def _same_link(a: str, b: str) -> bool:
    def norm(u: str) -> str:
        u = u.split("#", 1)[0].split("?", 1)[0].lower().rstrip("/")
        return u.split("://", 1)[-1]
    return norm(a) == norm(b)


async def urlhaus(session: aiohttp.ClientSession, key: str, address: Address) -> Answer:
    async with session.post(URLHAUS_URL, data={"host": address.host}, timeout=TIMEOUT,
                            headers={"Auth-Key": key, "user-agent": USER_AGENT}) as resp:
        if resp.status != 200:
            raise _Failed(_status_error(resp.status))
        body = await resp.json(content_type=None) or {}
    status = body.get("query_status") or body.get("query_staus")
    if status in ("no_results", "invalid_host"):
        return Answer("urlhaus", "clean")
    if status != "ok":
        raise _Failed("key" if "auth" in str(status).lower() else "format")
    urls = body.get("urls") or []
    online = [u for u in urls if u.get("url_status") == "online"]
    exact = [u for u in urls if _same_link(str(u.get("url") or ""), address.bare)]
    dbl = str((body.get("blacklists") or {}).get("spamhaus_dbl") or "")
    detail = {"online": len(online), "dbl": dbl}
    if exact or dbl in DBL_RED:
        return Answer("urlhaus", "listed", ("malware",) if exact else ("phishing",), detail)
    if shared(address):            # GitHub, Drive, Dropbox: others' files, not this link
        return Answer("urlhaus", "clean", (), detail)
    if online or dbl in DBL_ORANGE:
        return Answer("urlhaus", "suspicious", ("malware_host",), detail)
    return Answer("urlhaus", "clean", (), detail)


# --- VirusTotal ---------------------------------------------------------------------------------

async def virustotal(session: aiohttp.ClientSession, key: str, address: Address) -> Answer:
    if address.is_ip:
        return Answer("virustotal", "skipped")
    async with session.get(VIRUSTOTAL_URL.format(domain=address.site), timeout=TIMEOUT,
                           headers={"x-apikey": key, "user-agent": USER_AGENT}) as resp:
        if resp.status == 404:
            return Answer("virustotal", "clean", (), {"unknown": True})
        if resp.status != 200:
            raise _Failed(_status_error(resp.status))
        body = await resp.json(content_type=None) or {}
    attributes = (body.get("data") or {}).get("attributes") or {}
    stats = attributes.get("last_analysis_stats") or {}
    malicious, suspicious = int(stats.get("malicious") or 0), int(stats.get("suspicious") or 0)
    total = sum(int(v or 0) for v in stats.values())
    detail = {"malicious": malicious, "suspicious": suspicious, "total": total}
    if attributes.get("creation_date"):
        detail["created"] = datetime.fromtimestamp(int(attributes["creation_date"]), UTC)
    if shared(address):            # a file host, a brand's own site: the verdict is about others' uploads
        return Answer("virustotal", "clean", (), detail)
    if malicious >= 2:
        return Answer("virustotal", "listed", ("malicious",), detail)
    if malicious == 1 or suspicious >= 2:
        return Answer("virustotal", "suspicious", ("malicious",), detail)
    return Answer("virustotal", "clean", (), detail)


# --- RDAP: when the domain was registered ---------------------------------------------------------

async def rdap(session: aiohttp.ClientSession, address: Address) -> Answer:
    if address.is_ip:
        return Answer("rdap", "skipped")
    async with session.get(RDAP_URL.format(domain=address.site), timeout=TIMEOUT,
                           headers={"accept": "application/rdap+json", "user-agent": USER_AGENT}) as resp:
        if resp.status == 404:      # a zone without RDAP (.ru among them), or a name nobody holds
            return Answer("rdap", "skipped")
        if resp.status != 200:
            raise _Failed(_status_error(resp.status))
        body = await resp.json(content_type=None) or {}
    for event in body.get("events") or []:
        if event.get("eventAction") == "registration" and event.get("eventDate"):
            try:
                when = datetime.fromisoformat(str(event["eventDate"]).replace("Z", "+00:00"))
            except ValueError:
                break
            return Answer("rdap", "clean", (), {"created": when if when.tzinfo else when.replace(tzinfo=UTC)})
    return Answer("rdap", "skipped")


SOURCES = {"google": google, "yandex": yandex, "urlhaus": urlhaus, "virustotal": virustotal}


async def ask_all(session: aiohttp.ClientSession, keys: dict[str, str], address: Address) -> list[Answer]:
    """Every source with a key, and RDAP, at once."""
    calls = [_guard(name, SOURCES[name](session, keys[name], address)) for name in SOURCES if keys.get(name)]
    calls.append(_guard("rdap", rdap(session, address)))
    return list(await asyncio.gather(*calls))


async def try_key(session: aiohttp.ClientSession, source: str, key: str) -> str | None:
    """None when the source takes the key, else why not. Google is asked about
    its own test phishing page: an answer that is not JSON fails here, not at
    the first real link."""
    from bot.linkcheck.address import parse

    probe = {
        "google": "https://testsafebrowsing.appspot.com/s/phishing.html",   # hashed, never opened
        "yandex": "https://example.com/",
        "urlhaus": "https://example.com/",
        "virustotal": "https://example.com/",
    }[source]
    address = parse(probe)
    answer = await _guard(source, SOURCES[source](session, key.strip(), address))
    if answer.state == "failed":
        return answer.error or "format"
    return None

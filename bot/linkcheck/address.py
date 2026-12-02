"""What a link's address says by itself. Nothing here opens the link: the
owner chose (2026-12-01) that a check never visits it — a one-time link
(a sign-in, a password reset) would burn, and a phisher would learn that it
was clicked.

parse() reads the address; signals() lists what is suspicious in it;
expressions() builds the host-suffix / path-prefix strings that Google Safe
Browsing hashes (its URL canonicalization, as in its v4 and v5 specs)."""

from __future__ import annotations

import ipaddress
import re
import unicodedata
from dataclasses import dataclass
from urllib.parse import quote, unquote, unquote_to_bytes, urlsplit

# Second-level zones where a site is the third label (no Public Suffix List
# here: its package is one more pinned dependency for a few lines of guess).
SECOND_LEVEL = frozenset({
    "co.uk", "org.uk", "ac.uk", "gov.uk", "me.uk", "com.au", "net.au", "org.au", "co.nz", "co.jp", "ne.jp",
    "or.jp", "co.kr", "co.in", "net.in", "org.in", "com.br", "com.ar", "com.mx", "com.tr", "com.ua", "org.ua",
    "in.ua", "kiev.ua", "com.kz", "org.kz", "com.uz", "co.uz", "org.uz", "net.uz", "com.ru", "net.ru", "org.ru",
    "pp.ru", "msk.ru", "spb.ru", "msk.su", "com.by", "co.il", "co.za", "com.sg", "com.hk", "com.cn", "com.tw",
    "com.my", "co.id", "com.vn", "com.pl", "com.es", "co.th", "com.eg", "com.sa", "com.pk", "com.ng", "com.co",
})
# Hosting where anyone gets a site of their own as a subdomain: the site is
# that subdomain, and a page there is anyone's.
FREE_HOSTING = frozenset({
    "github.io", "pages.dev", "workers.dev", "netlify.app", "vercel.app", "web.app", "firebaseapp.com",
    "herokuapp.com", "blogspot.com", "appspot.com", "glitch.me", "onrender.com", "ngrok-free.app", "ngrok.io",
    "trycloudflare.com", "wixsite.com", "weebly.com", "notion.site", "tilda.ws", "webflow.io", "framer.website",
    "carrd.co", "repl.co", "replit.app", "myshopify.com", "azurewebsites.net", "r2.dev", "surge.sh", "fly.dev",
    "deno.dev", "neocities.org", "000webhostapp.com", "ucoz.ru", "narod.ru",
})
# Platforms where anyone uploads files under the platform's own name: a
# malware file there says nothing of the platform (URLhaus counted 100 on
# github.com, and the owner's GitHub link read 🟠 — 1.25.3). Only the exact
# link counts there; the brands' own sites are such platforms too (shared()).
SHARED_FILES = frozenset({
    "github.com", "githubusercontent.com", "gitlab.com", "bitbucket.org", "sourceforge.net", "dropbox.com",
    "dropboxusercontent.com", "discord.com", "discordapp.com", "discordapp.net", "mediafire.com", "mega.nz",
    "wetransfer.com", "we.tl", "pastebin.com", "archive.org", "amazonaws.com", "cloudfront.net",
    "azureedge.net", "windows.net", "1drv.ms", "box.com", "pcloud.com", "catbox.moe", "transfer.sh",
    "cloud.mail.ru", "disk.yandex.ru", "yadi.sk", "anonfiles.com", "gofile.io", "filebin.net", "bit.ly",
})
# Pages anyone makes on a big platform's own host.
FREE_PAGES = frozenset({"sites.google.com", "forms.gle", "telegra.ph", "teletype.in", "forms.yandex.ru"})
SHORTENERS = frozenset({
    "bit.ly", "bitly.com", "t.co", "tinyurl.com", "goo.gl", "is.gd", "v.gd", "cutt.ly", "ow.ly", "rb.gy", "t.ly",
    "shorturl.at", "clck.ru", "vk.cc", "goo.su", "tiny.cc", "rebrand.ly", "buff.ly", "lnkd.in", "s.id", "bl.ink",
    "short.io", "u.to", "x.gd", "qps.ru", "surl.li", "cli.re",
})
# Brands phishing dresses up as: the word in an address, the company, its
# real sites. any_tld: the brand's own country sites (google.de, yandex.kz).
@dataclass(frozen=True)
class Brand:
    word: str
    name: str
    main: str                # the site to type instead
    sites: frozenset[str]
    any_tld: bool = False


def _brand(words: str, name: str, sites: str, any_tld: bool = False) -> list[Brand]:
    return [Brand(w, name, sites.split()[0], frozenset(sites.split()), any_tld) for w in words.split()]


BRANDS: tuple[Brand, ...] = tuple(
    _brand("google gmail youtube", "Google",
           "google.com gmail.com youtube.com youtu.be goo.gl g.co googleusercontent.com googleapis.com gstatic.com "
           "withgoogle.com android.com googlemail.com blogspot.com googleblog.com googlesource.com", any_tld=True)
    + _brand("apple icloud", "Apple", "apple.com icloud.com me.com apple.news")
    + _brand("microsoft outlook office365 hotmail", "Microsoft",
             "microsoft.com live.com outlook.com office.com office365.com microsoftonline.com sharepoint.com "
             "onedrive.com bing.com skype.com xbox.com azure.com windows.net hotmail.com msn.com")
    + _brand("telegram", "Telegram", "telegram.org t.me telegram.me telegra.ph telesco.pe tg.dev fragment.com")
    + _brand("whatsapp", "WhatsApp", "whatsapp.com wa.me whatsapp.net")
    + _brand("instagram", "Instagram", "instagram.com instagr.am ig.me cdninstagram.com")
    + _brand("facebook", "Facebook", "facebook.com fb.com fb.me messenger.com meta.com facebookmail.com")
    + _brand("linkedin", "LinkedIn", "linkedin.com lnkd.in")
    + _brand("github", "GitHub", "github.com github.io githubusercontent.com github.dev")
    + _brand("yandex", "Яндекс", "yandex.ru ya.ru yandex.net yastatic.net yandex.com", any_tld=True)
    + _brand("vkontakte", "ВКонтакте", "vk.com vk.ru vk.me vkontakte.ru userapi.com")
    + _brand("gosuslugi", "Госуслуги", "gosuslugi.ru")
    + _brand("sberbank", "Сбер", "sberbank.ru sber.ru sberbank.com")
    + _brand("tinkoff tbank", "Т-Банк", "tbank.ru tinkoff.ru")
    + _brand("paypal", "PayPal", "paypal.com paypal.me")
    + _brand("amazon", "Amazon", "amazon.com", any_tld=True)
    + _brand("binance", "Binance", "binance.com")
    + _brand("steam steampowered steamcommunity", "Steam", "steampowered.com steamcommunity.com")
    + _brand("netflix", "Netflix", "netflix.com")
    + _brand("wildberries", "Wildberries", "wildberries.ru wb.ru")
    + _brand("ozon", "Ozon", "ozon.ru ozon.com")
    + _brand("avito", "Авито", "avito.ru")
    + _brand("uzum", "Uzum", "uzum.uz")
    + _brand("payme", "Payme", "payme.uz")
)
# Real sites one letter from a brand's word: not lookalikes.
NOT_LOOKALIKES = frozenset({"goggle", "paypay"})
# Letters and digits that pass for others: «раураl» in Cyrillic, «paypa1».
_CONFUSABLE = str.maketrans({
    "а": "a", "в": "b", "е": "e", "ё": "e", "к": "k", "м": "m", "н": "h", "о": "o", "р": "p", "с": "c", "т": "t",
    "у": "y", "х": "x", "і": "i", "ј": "j", "ѕ": "s", "ԁ": "d", "ӏ": "l", "ɡ": "g", "ո": "n", "ս": "u", "ν": "v",
    "ο": "o", "α": "a", "ε": "e", "ι": "i", "κ": "k", "ρ": "p", "τ": "t", "υ": "u", "χ": "x", "0": "o", "1": "l",
    "3": "e", "5": "s", "4": "a", "7": "t", "8": "b", "@": "a", "$": "s",
})
_PATH_SAFE = "/%:@!$&'()*+,;=-._~"
CODE_SCHEMES = frozenset({"javascript", "data", "vbscript", "file"})
WEB_SCHEMES = frozenset({"http", "https"})


@dataclass(frozen=True)
class Address:
    url: str           # with a scheme
    scheme: str
    host: str          # ASCII (punycode), lower case, no trailing dot; "" for a non-web scheme
    unicode_host: str  # as a person reads it
    site: str          # the registrable domain: «example.co.uk», «user.github.io»; the host for an IP
    path: str
    query: str
    userinfo: str
    is_ip: bool

    @property
    def web(self) -> bool:
        return self.scheme in WEB_SCHEMES and bool(self.host)

    @property
    def lookup(self) -> str:
        """The address for hashing: the ASCII host, no user info or port."""
        return f"{self.scheme}://{self.host}{self.path or '/'}" + (f"?{self.query}" if self.query else "")

    @property
    def bare(self) -> str:
        """The address without its query and fragment: what full-URL sources get."""
        return f"{self.scheme}://{self.host}{quote(self.path or '/', safe=_PATH_SAFE)}"


@dataclass(frozen=True)
class Signal:
    level: str   # "red", "orange", "info"
    kind: str
    args: tuple[tuple[str, str], ...] = ()

    def arg(self, name: str) -> str:
        return dict(self.args).get(name, "")


def _ascii_host(host: str) -> str:
    labels = []
    for label in host.split("."):
        if label.isascii():
            labels.append(label)
        else:
            try:
                labels.append("xn--" + label.encode("punycode").decode("ascii"))
            except UnicodeError:
                labels.append(label)
    return ".".join(labels)


def _unicode_host(host: str) -> str:
    labels = []
    for label in host.split("."):
        if label.startswith("xn--"):
            try:
                labels.append(label[4:].encode("ascii").decode("punycode"))
                continue
            except UnicodeError:
                pass
        labels.append(label)
    return ".".join(labels)


def site_of(host: str) -> str:
    labels = host.split(".")
    if len(labels) <= 2:
        return host
    last2 = ".".join(labels[-2:])
    if last2 in SECOND_LEVEL or last2 in FREE_HOSTING:
        return ".".join(labels[-3:])
    return last2


def parse(raw: str) -> Address | None:
    """The link as Telegram gives it — «example.com/x» too; None for what is not one."""
    text = re.sub(r"[\t\r\n]", "", (raw or "").strip())
    if not text:
        return None
    match = re.match(r"^([a-z][a-z0-9+.-]*):", text, re.IGNORECASE)
    if match and match.group(1).lower() not in WEB_SCHEMES and not re.match(r"^[^:/]+:\d+(/|$)", text):
        scheme = match.group(1).lower()
        return Address(text, scheme, "", "", "", "", "", "", False)
    if not match:                 # «example.com/x»: a browser goes to https first
        text = "https://" + text.lstrip("/")
    parts = urlsplit(text)
    netloc = parts.netloc
    userinfo = netloc.rsplit("@", 1)[0] if "@" in netloc else ""
    host = (parts.hostname or "").strip(".").lower()
    if not host:
        return None
    host = re.sub(r"\.{2,}", ".", host)
    is_ip = _ip(host) is not None
    ascii_host = host if is_ip else _ascii_host(host)
    unicode_host = host if is_ip else _unicode_host(ascii_host)
    return Address(
        url=text, scheme=parts.scheme.lower(), host=ascii_host, unicode_host=unicode_host,
        site=ascii_host if is_ip else site_of(ascii_host), path=parts.path or "/", query=parts.query,
        userinfo=unquote(userinfo), is_ip=is_ip,
    )


def _ip(host: str) -> str | None:
    """The host as a dotted IPv4 / IPv6 address when it is one — also the
    forms browsers accept: «3279880203», «0xC3.0x7F.0.11»."""
    host = host.strip("[]")
    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        pass
    parts = host.split(".")
    if not 1 <= len(parts) <= 4 or not all(re.fullmatch(r"0x[0-9a-f]+|0[0-7]*|[1-9][0-9]*", p) for p in parts):
        return None
    try:
        nums = [int(p, 16) if p.startswith("0x") else int(p, 8) if p.startswith("0") and len(p) > 1 else int(p)
                for p in parts]
    except ValueError:
        return None
    value = 0
    for n in nums[:-1]:
        if n > 255:
            return None
        value = value * 256 + n
    last_bytes = 5 - len(parts)
    if nums[-1] >= 256 ** last_bytes:
        return None
    value = value * 256 ** last_bytes + nums[-1]
    return str(ipaddress.IPv4Address(value))


# --- Google Safe Browsing: canonicalization and expressions ---------------------------

def _escape(raw: bytes) -> str:
    """Percent-escape what Safe Browsing escapes: <= 0x20, >= 0x7F, «#», «%»."""
    return "".join(f"%{b:02X}" if b <= 0x20 or b >= 0x7F or b in (0x23, 0x25) else chr(b) for b in raw)


def _clean_path(path: bytes) -> bytes:
    segments: list[bytes] = []
    for segment in path.split(b"/"):
        if segment in (b"", b"."):
            continue
        if segment == b"..":
            if segments:
                segments.pop()
            continue
        segments.append(segment)
    tail = b"/" if path.endswith((b"/", b"/.", b"/..")) and segments else b""
    return b"/" + b"/".join(segments) + tail


def canonical(url: str) -> tuple[str, str, str | None]:
    """(host, path, query or None), canonicalized as Safe Browsing does: on
    bytes, unescaped until nothing is left, then escaped once."""
    raw = re.sub(r"[\t\r\n]", "", url.strip()).split("#", 1)[0].encode("utf-8")
    for _ in range(1024):
        once = unquote_to_bytes(raw)
        if once == raw:
            break
        raw = once
    if not re.match(rb"^[A-Za-z][A-Za-z0-9+.-]*://", raw):
        raw = b"https://" + raw          # the scheme is not part of an expression: any one splits the same
    rest = raw.split(b"://", 1)[1]
    cuts = [i for i in (rest.find(b"/"), rest.find(b"?")) if i >= 0]
    cut = min(cuts) if cuts else len(rest)
    authority, tail = rest[:cut], rest[cut:]
    host = authority.rsplit(b"@", 1)[-1]
    if not host.startswith(b"["):
        host = host.split(b":", 1)[0]
    host = re.sub(rb"\.{2,}", b".", host.strip(b".")).lower()
    ip = _ip(host.decode("latin-1"))
    if ip is not None:
        host = ip.encode("ascii")
    path, query = tail.split(b"?", 1) if b"?" in tail else (tail, None)
    return _escape(host), _escape(_clean_path(path or b"/")), (_escape(query) if query is not None else None)


def expressions(url: str) -> list[str]:
    """The host-suffix / path-prefix strings Safe Browsing looks up for a URL
    — at most 5 hosts × 6 paths, in the spec's order, without repeats."""
    host, path, query = canonical(url)
    hosts = [host]
    if _ip(host) is None:
        parts = host.split(".")
        start = max(len(parts) - 5, 1)
        hosts += [".".join(parts[i:]) for i in range(start, len(parts) - 1)]
    paths = ([f"{path}?{query}"] if query is not None else []) + [path]
    dirs = [d for d in path.split("/")[1:-1] if d]
    prefix = "/"
    paths.append(prefix)
    for d in dirs[:3]:
        prefix += d + "/"
        paths.append(prefix)
    found = [h + p for h in dict.fromkeys(hosts) for p in dict.fromkeys(paths)]
    return list(dict.fromkeys(found))


# --- what the address says ------------------------------------------------------------

def _scripts(label: str) -> set[str]:
    return {unicodedata.name(ch, "?").split()[0] for ch in label if ch.isalpha()}


def _skeleton(text: str) -> str:
    text = text.lower().translate(_CONFUSABLE)
    return text.replace("rn", "m").replace("vv", "w")


def _distance(a: str, b: str) -> int:
    """Optimal string alignment distance: «gooogle» → «google» is 1."""
    rows = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
    for i in range(len(a) + 1):
        rows[i][0] = i
    for j in range(len(b) + 1):
        rows[0][j] = j
    for i in range(1, len(a) + 1):
        for j in range(1, len(b) + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            rows[i][j] = min(rows[i - 1][j] + 1, rows[i][j - 1] + 1, rows[i - 1][j - 1] + cost)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                rows[i][j] = min(rows[i][j], rows[i - 2][j - 2] + 1)
    return rows[len(a)][len(b)]


def _slip(text: str, word: str) -> bool:
    """text is word with two neighbouring letters swapped or one letter typed
    twice — given that the two are one edit apart."""
    return sorted(text) == sorted(word) or (len(text) > len(word) and any(
        text[i] == text[i + 1] and text[:i] + text[i + 1:] == word for i in range(len(word))))


def _official(brand: Brand, site: str) -> bool:
    if site in brand.sites:
        return True
    if brand.any_tld:
        # A country's zone only («google.de», «amazon.co.uk»): «google.top» and
        # «yandex.click» are anyone's to register (until 1.25.5 they passed).
        label, _, zone = site.partition(".")
        country = (len(zone) == 2 and zone.isascii() and zone.isalpha()) or zone in SECOND_LEVEL
        return country and any(label == s.split(".")[0] for s in brand.sites)
    return False


def shared(address: Address) -> bool:
    """A platform anyone uploads to: a brand's own site, a file host, a shortener."""
    site = address.site
    return (site in SHARED_FILES or address.host in SHARED_FILES or site in SHORTENERS
            or any(_official(brand, site) for brand in BRANDS))


def impersonated(address: Address) -> Brand | None:
    """The brand the address dresses up as, when it is not that brand's site."""
    if not address.web or address.is_ip:
        return None
    unicode_site = _unicode_host(address.site)
    label = unicode_site.split(".")[0]
    skeleton = _skeleton(label)
    words = [w for w in re.split(r"[-_.0-9]+", skeleton) if w]
    sub_labels = [_skeleton(x) for x in _unicode_host(address.host).split(".")[:-len(address.site.split("."))]]
    for brand in BRANDS:
        if _official(brand, address.site) or any(_official(b, address.site) for b in BRANDS if b.name == brand.name):
            continue
        word = brand.word
        if skeleton == word:                     # «paypal.xyz», «google.top», «paypa1», «раураl»
            return brand
        # «paypal-secure», «telegrampremium», «accounts.google.com.verify.ru»
        if word in words or word in sub_labels or (len(word) >= 6 and word in skeleton):
            return brand
        # One letter off, «gooogle», «tinkof» — for a word of six letters or more:
        # a shorter one is one letter from a real site («gmail» — mail.ru, «avito»
        # — avto.ru, «steam» — stream.com, «tbank» — bank.ru; all read 🟠 until
        # 1.25.5). A word of four or five: only the slips that make no other real
        # word — two letters swapped, one typed twice («gmial», «appple»; 1.27.1).
        if (skeleton not in NOT_LOOKALIKES and _distance(skeleton, word) == 1
                and (len(word) >= 6 or (len(word) >= 4 and _slip(skeleton, word)))):
            return brand
    return None


def signals(address: Address, shown: str | None = None) -> list[Signal]:
    """What the address says by itself, most serious first. shown: the text
    a Telegram text link wore, when it looked like an address."""
    if address.scheme in CODE_SCHEMES:
        return [Signal("red", "code", (("scheme", address.scheme),))]
    if not address.web:
        return [Signal("info", "not_web", (("scheme", address.scheme),))]
    found: list[Signal] = []
    # Only a text that is an address itself: «Читать на vc.ru» is a phrase, and
    # parsed as a host it never equals the site it leads to (🟠 until 1.25.5).
    if shown and not re.search(r"\s", shown.strip()):
        try:
            seen = parse(shown)
        except ValueError:
            seen = None
        if seen is not None and seen.web and "." in seen.host and seen.site != address.site:
            found.append(Signal("orange", "text_mismatch", (("shown", seen.unicode_host),)))
    if address.userinfo:
        found.append(Signal("orange", "userinfo", (("userinfo", address.userinfo),)))
    if address.is_ip:
        found.append(Signal("orange", "ip"))
    mixed = [label for label in address.unicode_host.split(".") if len(_scripts(label)) > 1]
    if mixed:
        found.append(Signal("orange", "mixed", (("label", mixed[0]),)))
    brand = impersonated(address)
    if brand is not None:
        found.append(Signal("orange", "lookalike", (("brand", brand.name), ("official", brand.main))))
    if address.host in SHORTENERS or address.site in SHORTENERS:
        found.append(Signal("info", "shortener"))
    elif (address.site.split(".", 1)[-1] in FREE_HOSTING or address.host in FREE_PAGES
          or (address.host == "docs.google.com" and address.path.startswith("/forms"))):
        found.append(Signal("info", "free_hosting"))
    if address.scheme == "http":
        found.append(Signal("info", "http"))
    return found

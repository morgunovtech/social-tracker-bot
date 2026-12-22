"""An account that advertises with its name: «Продвину тг канал в космос» under
a stock «Круто, спасибо! 🔥».

The comment itself is harmless, so the model calls it fine — and it must not
learn the name: names of authors never leave the server (bot/classifier.py).
This check is local. The name alone proves nothing (a reader may run a shop or
trade); it takes a promotional name AND a stock phrase, and even then the owner
only gets a quiet card.
"""

from __future__ import annotations

import re

# What such accounts sell, as it stands in the names met in the group's history of 2022–2026.
_PROMO_NAME = re.compile(
    r"продвин(?:у|ем|уть)\b|продвиж|раскрут|накрут|\bклиент(?:ы|ов)\b|\bв топ\b|лидоген|\bsmm\b|\bсмм\b"
    r"|трейд(?:ер|инг)|\bкрипт(?!ограф|олог|он\b)|форекс|заработ|пассивн\w* доход|казино|\bставк[иа]\b|\bvpn\b|\bвпн\b"
    r"|интернет.магазин|\btrad(?:er|ing)\b|\bcrypto|\bforex\b|\bcasino\b|\bbetting\b|\bpromo(?:te|tion)?\b"
    r"|милф|интим|эскорт|18\+|\bescort\b|\bonlyfans\b",
    re.IGNORECASE,
)
# The praise that fits under any post.
_STOCK = re.compile(
    r"\b(?:здорово|круто|крут(?:ой|ая|ые)|классн\w+|отличн\w+|интересн\w+|супер|спасибо|благодар\w+|шикарн\w+"
    r"|полезн\w+|огонь|понравил\w+|great|awesome|nice|thanks|thank you|cool|interesting|amazing)\b",
    re.IGNORECASE,
)
STOCK_MAX_CHARS = 160   # a longer comment says something of its own
STOCK_START = 40        # the praise opens the comment


def is_promo(name: str, text: str) -> bool:
    """A promotional name over a stock phrase. A comment without text is not judged."""
    text = " ".join(text.split())
    shown, login, _ = name.rpartition(" (@")   # as comments._author adds it: a login is not what a reader sees as the name
    return bool(
        0 < len(text) <= STOCK_MAX_CHARS and _PROMO_NAME.search(shown if login else name)
        and _STOCK.search(text[:STOCK_START])
    )

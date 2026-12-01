"""What every reputation source returns: a week of numbers, or a failure."""

from __future__ import annotations

import re
from dataclasses import dataclass, field


class Failure(Exception):
    """A source did not answer the way it should; code as watchdog.reason()
    reads it ('rejected:403', 'timeout', …) or one of the source codes."""

    def __init__(self, code: str, api: str = ""):
        super().__init__(code)
        self.code = code
        self.api = api  # the provider's own error code, when its answer carried one


def brand_pattern(words: list[str]) -> str:
    """One regular expression for the brand words, in the syntax Search
    Console's RE2 and Python's re share: a space inside a word matches a
    space or nothing («good pass» finds «goodpass»), and «е» and «ё» are one
    letter — people type «семен» for «Семён». Case is the caller's flag."""
    def piece(text: str) -> str:
        return "".join("[её]" if ch in "её" else re.escape(ch) for ch in text)
    return "|".join(r"\s*".join(piece(part) for part in word.split()) for word in words if word.strip())


@dataclass
class Week:
    """One source's week. total — impressions, retrievals or links; clicks —
    for searches; by — what the total is made of (a query, an assistant, a
    site), where — the hosts it concerns; places — properties, zones or sites
    read."""

    total: int = 0
    clicks: int = 0
    by: dict[str, int] = field(default_factory=dict)
    where: dict[str, int] = field(default_factory=dict)
    places: int = 0

    def add(self, name: str, count: int, clicks: int = 0, host: str = "") -> None:
        self.total += count
        self.clicks += clicks
        if name:
            self.by[name] = self.by.get(name, 0) + count
        if host:
            self.where[host] = self.where.get(host, 0) + count

    def top(self, n: int = 3, of: str = "by") -> list[tuple[str, int]]:
        counts = getattr(self, of)
        return sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:n]

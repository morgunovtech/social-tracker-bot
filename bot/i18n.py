"""The interface language: Russian (default) or English.

The mechanism is botkit.i18n — t(), plural(), set_language() (BOT_LANG, «ru»
by default); this module only tells it where English lives. Every user-facing
string is written in Russian in the code and is the lookup key of
bot/locales/en/; a string without an English entry falls back to Russian — a
test renders every screen and alert in English and fails on the first
Cyrillic letter, so a key that drifts is caught.

Strings that are built at import time (platform labels, monitor names,
checklist items, weekday names) stay Russian in their constants and are
translated where they are shown: t() is called at render time, after
set_language() ran at startup.
"""

from __future__ import annotations

from botkit.i18n import language, plural, register, set_language, t

LANGUAGES = ("ru", "en")


def _english() -> tuple[dict[str, str], dict[str, tuple[str, str]]]:
    from bot.locales.en import PLURALS, STRINGS

    return STRINGS, PLURALS


register("en", _english)


def english(key: str) -> str:
    """The English of a line, whatever language the bot speaks now."""
    return _english()[0].get(key, key)


__all__ = ["LANGUAGES", "english", "language", "plural", "set_language", "t"]

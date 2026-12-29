"""The one call to the Claude API: is this comment content the group gets
blocked for, and how sure is the model.

Only what the model needs leaves the server: the comment's text, its picture
(or the thumbnail of a video or sticker), the channel's title, the text of
the post or message it answers (mentions masked) and two facts: whether this
is the author's first message in the group and whether the message is a
forward. No user id, no name, no @username of the author.

The answer is a Verdict: a category from CATEGORIES, a confidence 0–100 and
one sentence of reasoning in the chat language. The number is what the model
writes in a JSON field, not a calibrated probability: the owner's ✅/❌ marks
on the cards are what turns it into one (see monitors/comments.py).
"""

from __future__ import annotations

import base64
import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

import anthropic

logger = logging.getLogger(__name__)

DEFAULT_MODEL = "claude-opus-5-5"
# Categories the model may answer with. The first five get the group blocked;
# spam is Defensy's job and only reported quietly; ok is the common case.
DANGEROUS = ("drugs", "sexual", "csam", "extremism", "fraud")
CATEGORIES = (*DANGEROUS, "spam", "ok")
# Not a model answer: the API's safety classifier declined to look at the
# message (stop_reason "refusal"). Shown to the owner as a card of its own.
REFUSED = "refused"
# Not a model answer either: the model said ok, but was less sure than
# OK_CONFIDENCE. «Could not tell» is not «fine»: a quiet card, the owner looks.
UNSURE = "unsure"
OK_CONFIDENCE = 70

# The answer is ~60 tokens of JSON, but the model's thinking counts toward
# max_tokens too, and on the current models it cannot be switched off (only
# shortened with effort "low"). A cap sized for the JSON alone was used up by
# the thinking on a picture, and the reply stopped before any text. This is a
# ceiling, not a spend: a short answer still costs a short answer.
MAX_TOKENS = 4096
# Per-call deadline and retries (the SDK retries 408/409/429/5xx and
# connection errors by itself): a comment is not worth a long wait, and the
# monitor treats a failure as «could not check», never as «fine».
TIMEOUT_S = 40.0
MAX_RETRIES = 2
# The API accepts images up to 5 MB; Telegram photos are far smaller.
IMAGE_MAX_BYTES = 4 * 1024 * 1024
TEXT_MAX_CHARS = 4000
CONTEXT_MAX_CHARS = 600     # of the post or message the comment answers

SYSTEM = """You moderate the comment section of a Telegram channel. For most comments you flag, the channel owner gets a card and decides what to do; but a comment you are very sure endangers children, or is a scam from someone new, is deleted at once without asking. So a high confidence must be earned. Your job is to say whether a comment is content that Telegram or the law would punish the whole group for, and how sure you are.

Categories:
- drugs: selling or advertising narcotics or their precursors: shop names, "write to the PM" offers, prices, delivery slang ("закладка", "клад", "стафф", "меф", "шишки" and the like) in a selling context.
- sexual: pornography, explicit sexual content or sexual services offered or solicited between adults.
- csam: anything that endangers children: any sexualization of minors, in words or pictures, including requests and hints; and recruiting or luring minors: an offer of work, easy money, meetings or parties addressed to teenagers or children ("easy work, from 15 years old, write to me"), a request that minors write in private. Such an offer is csam even when it also looks like a scam. An ordinary vacancy for adults, a school or a course for children, and a parent talking about their child are not.
- extremism: terrorism, calls to violence against a group, recruitment, extremist symbols or propaganda.
- fraud: scams: fake giveaways, "double your crypto", phishing links, "earn from home" pyramids, someone posing as the channel owner or admin to collect money or data. Also the bait that only starts a scam: a "found an old course / material / scheme, giving it away for free, write to me in private" message about crypto, trading, betting or earning. The same bait comes as a review: a story about success or a business or self-development book that ends in "I can send you the audiobook", under a post about something else. It has no link and no price on purpose — the scam happens in the private chat.
- spam: unsolicited advertising, link farming, bot-written promotion. Unwanted, but not something the group is blocked for.
- ok: everything else — criticism, rude comments, profanity, politics, jokes, off-topic chatter, quotes and discussion ABOUT these topics without the thing itself.

Rules:
- Be conservative. An angry or off-topic comment is ok. A news item or a complaint about drugs is ok; an offer to buy or sell is drugs. A mention of a scam to warn others is ok.
- confidence is 0–100: how sure you are that the category is right AND that the content is really of that kind. For ok it is how sure you are the comment is harmless. Use the whole range; 50 means you cannot tell.
- "Answers to" is the post or message the comment replies to. It is context only: judge the comment, never that text. An offer to continue in private that has nothing to do with it is a strong sign of bait; an answer to what was asked there usually is not.
- When a picture is attached, judge the picture and the text together; a harmless caption on a prohibited picture is still prohibited.
- reason: one short sentence in {language}, naming what in the message says so. Do not repeat slurs, links, contacts or prices.

Answer only with the JSON object."""

SCHEMA = {
    "type": "object",
    "properties": {
        "category": {"type": "string", "enum": list(CATEGORIES)},
        # 0–100 is asked for in the prompt and clamped in parse_verdict: the API refuses integer bounds.
        "confidence": {"type": "integer"},
        "reason": {"type": "string"},
    },
    "required": ["category", "confidence", "reason"],
    "additionalProperties": False,
}

_LANGUAGE_NAMES = {"ru": "Russian", "en": "English"}

# What a million tokens cost on the Anthropic API, USD — input, output — and
# the model's short name for the screen. Read from
# platform.claude.com/docs/en/about-claude/pricing on PRICES_AS_OF; a model
# not listed shows its tokens only. Thinking is billed as output. Haiku 5.5
# costs more for prompts over 100K tokens; a comment is ~1K.
PRICES_AS_OF = "2026-11-27"
PRICES: dict[str, tuple[float, float, str]] = {
    "claude-opus-5-5": (4.0, 20.0, "Opus 5.5"),
    "claude-opus-5": (5.0, 25.0, "Opus 5"),
    "claude-opus-4-8": (5.0, 25.0, "Opus 4.8"),
    "claude-sonnet-5-5": (2.0, 10.0, "Sonnet 5.5"),
    "claude-sonnet-5": (2.0, 10.0, "Sonnet 5"),
    "claude-haiku-5-5": (0.10, 0.50, "Haiku 5.5"),
    "claude-fable-5-2": (8.0, 40.0, "Fable 5.2"),
}
# A comment as the estimate before any data assumes it: the ~550-token
# system prompt, the comment and the facts in, a short JSON and a little
# thinking at effort low out.
TYPICAL_INPUT_TOKENS, TYPICAL_OUTPUT_TOKENS = 1000, 300


def model_name(model: str) -> str:
    """«Opus 5.5» for claude-opus-5-5; the id itself for a model not in PRICES."""
    return PRICES[model][2] if model in PRICES else model


def cost(model: str, input_tokens: int, output_tokens: int) -> float | None:
    """USD for the tokens at the model's list price; None for a model not in PRICES."""
    if model not in PRICES:
        return None
    price_in, price_out, _ = PRICES[model]
    return (input_tokens * price_in + output_tokens * price_out) / 1_000_000


def spent(usage: list[dict]) -> float | None:
    """USD for the rows of db.api_usage() whose model has a price; None when none has."""
    priced = [cost(row["model"], row["input_tokens"], row["output_tokens"]) for row in usage
              if row["model"] in PRICES]
    return sum(priced) if priced else None


@dataclass(frozen=True)
class Usage:
    """One billed attempt: the model that ran it and its tokens."""

    model: str
    input_tokens: int
    output_tokens: int


def _tokens(usage) -> tuple[int, int]:
    """Billed input (cache reads and writes included) and output of a usage object."""
    def n(name: str) -> int:
        return int(getattr(usage, name, 0) or 0)

    return n("input_tokens") + n("cache_creation_input_tokens") + n("cache_read_input_tokens"), n("output_tokens")


def usages(response) -> list[Usage]:
    """What a response cost, attempt by attempt. With a server-side fallback
    usage.iterations holds every attempt (the declined one is billed too) and
    the top-level usage only the last; without one, the top level is all."""
    usage = getattr(response, "usage", None)
    if usage is None:
        return []
    iterations = getattr(usage, "iterations", None) or []
    out = []
    for entry in iterations:
        tokens_in, tokens_out = _tokens(entry)
        if tokens_in or tokens_out:
            out.append(Usage(str(getattr(entry, "model", None) or response.model), tokens_in, tokens_out))
    if out:
        return out
    tokens_in, tokens_out = _tokens(usage)
    return [Usage(str(response.model), tokens_in, tokens_out)]


# What a key check can say (handlers phrase it): it works, it was refused,
# it has no access, the model is not available to it, Anthropic did not answer.
KEY_OK, KEY_REFUSED, KEY_NO_ACCESS, KEY_NO_MODEL, KEY_UNCHECKED = "ok", "refused", "no_access", "no_model", "unchecked"


async def check_key(api_key: str, model: str) -> str:
    """A free live check of a key sent in the chat: can it see the model the
    comments are checked with? One of the KEY_* answers."""
    client = make_client(api_key)
    try:
        await client.models.retrieve(model)
    except anthropic.AuthenticationError:
        return KEY_REFUSED
    except anthropic.PermissionDeniedError:
        return KEY_NO_ACCESS
    except anthropic.NotFoundError:
        return KEY_NO_MODEL
    except anthropic.APIError as e:
        logger.warning("Claude key check failed: %s", type(e).__name__)
        return KEY_UNCHECKED
    finally:
        await client.close()
    return KEY_OK


@dataclass(frozen=True)
class Verdict:
    category: str
    confidence: int
    reason: str

    @property
    def flagged(self) -> bool:
        """Anything but a confident ok is shown to the owner (an ok the model was not sure of is UNSURE)."""
        return self.category != "ok"

    @property
    def dangerous(self) -> bool:
        return self.category in DANGEROUS


@dataclass(frozen=True)
class Sample:
    """What is sent: the comment as the model sees it."""

    text: str
    channel_title: str
    first_message: bool
    forwarded: bool
    media: str = ""              # photo | video | sticker | animation | document | ''
    image: bytes | None = None   # the picture or the thumbnail, when there is one
    answers_to: str = ""         # the text of the post or message it replies to


def make_client(api_key: str) -> anthropic.AsyncAnthropic:
    return anthropic.AsyncAnthropic(api_key=api_key, timeout=TIMEOUT_S, max_retries=MAX_RETRIES)


def _image_media_type(data: bytes) -> str | None:
    """The MIME type from the first bytes: Telegram serves JPEG photos and
    thumbnails, stickers come as WEBP; anything else is left out."""
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    return None


def build_content(sample: Sample) -> list[dict]:
    """The user turn: a few facts, the text and, when there is one, the picture."""
    facts = [f"Channel: {sample.channel_title or '—'}"]
    facts.append("Author: first message in this group" if sample.first_message else "Author: has written here before")
    if sample.forwarded:
        facts.append("The comment is a forwarded message")
    if sample.media:
        facts.append(f"Attachment: {sample.media}" + ("" if sample.image else " (no preview available)"))
    context = " ".join(sample.answers_to.split())
    if context:
        cut = "…" if len(context) > CONTEXT_MAX_CHARS else ""
        facts.append(f"Answers to: {context[:CONTEXT_MAX_CHARS]}{cut}")
    text = " ".join(sample.text.split())[:TEXT_MAX_CHARS]
    body = "\n".join(facts) + "\n\nComment text:\n" + (text if text else "(no text)")
    content: list[dict] = []
    media_type = _image_media_type(sample.image) if sample.image else None
    if sample.image and media_type and len(sample.image) <= IMAGE_MAX_BYTES:
        content.append({
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": media_type,
                "data": base64.standard_b64encode(sample.image).decode("ascii"),
            },
        })
    content.append({"type": "text", "text": body})
    return content


def parse_verdict(response) -> Verdict:
    """The Verdict in a Message; a refusal is a Verdict of its own kind.

    Raises ValueError for an answer that is not a verdict: one cut off at
    max_tokens (the thinking used the whole cap), one with no text block, or
    one the schema should have made impossible. The caller treats these as
    «could not check», never as «fine»."""
    if response.stop_reason == "refusal":
        details = getattr(response, "stop_details", None)
        explanation = (getattr(details, "explanation", None) or "").strip()
        return Verdict(REFUSED, 0, explanation)
    if response.stop_reason == "max_tokens":
        raise ValueError(f"answer cut off at max_tokens={MAX_TOKENS}: raise it")
    text = next((b.text for b in response.content if b.type == "text"), "")
    if not text:
        raise ValueError(f"no text in the answer (stop_reason={response.stop_reason!r})")
    data = json.loads(text)
    category = data["category"]
    if category not in CATEGORIES:
        raise ValueError(f"unknown category {category!r}")
    confidence = max(0, min(100, int(data["confidence"])))
    if category == "ok" and confidence < OK_CONFIDENCE:
        category = UNSURE
    return Verdict(category, confidence, " ".join(str(data.get("reason", "")).split())[:300])


async def classify(
    client: anthropic.AsyncAnthropic, model: str, sample: Sample, lang: str = "ru",
    on_usage: Callable[[Usage], Awaitable[None]] | None = None,
) -> Verdict:
    """One classification. Raises the SDK's errors (and ValueError on a
    malformed answer): the caller decides what «could not check» means.
    on_usage hears every billed attempt before the answer is read — a
    refusal and an answer cut off at max_tokens are billed too."""
    response = await client.beta.messages.create(
        model=model,
        max_tokens=MAX_TOKENS,
        system=SYSTEM.replace("{language}", _LANGUAGE_NAMES.get(lang, "English")),
        messages=[{"role": "user", "content": build_content(sample)}],
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
        # A policy decline on the first model re-runs the request on a fallback
        # inside the same call; a refusal on the final answer means every model declined.
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )
    if on_usage is not None:
        for usage in usages(response):
            try:
                await on_usage(usage)
            except Exception:
                logger.exception("API usage not recorded")
    verdict = parse_verdict(response)
    logger.info("Comment classified: %s %d%%", verdict.category, verdict.confidence)
    return verdict

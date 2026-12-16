"""Reply drafts in the owner's voice for the comments that wait for him.

One call to Claude for a handful of comments, on the owner's press only
(💬 Комментарии → «✍️ Черновики ответов»), on his key. What leaves the server:
each comment's text, the network and what it is under (a post's first
words, a video's title, a repository) — and as the examples of his voice,
his own earlier replies with the comments they answered. No author's name,
id or @username: an @mention inside a text is masked too (_masked).

The bot never posts a draft: the owner copies it (a <code> block copies on
a tap), changes what he wants and answers himself.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Awaitable, Callable

import anthropic

from bot import classifier
from bot.classifier import Usage

logger = logging.getLogger(__name__)

# Comments drafted at once: the answer fits one Telegram message with their excerpts.
AT_ONCE = 6
MAX_TOKENS = 8000
DRAFT_LEN = 600
EXAMPLES = 25

SYSTEM = """You draft replies to comments for the owner of a few social accounts (a Telegram channel, YouTube, Instagram, GitHub). The owner reads each draft, changes what he wants and posts it himself.

Write the way the owner writes. The examples are his real replies, each with the comment it answered: copy his length, his greeting or the lack of one, his punctuation, emoji, slang, formality (ты or вы) and humour. Without examples, write short, warm and plain, in the first person, as a person and not a brand.

Rules:
- Answer in the language of the comment.
- Keep it short: one or two sentences, unless the comment asks a real question that needs more.
- Never invent facts, plans, dates, prices, links or promises. Where the answer needs something only the owner knows, write a placeholder in square brackets in the comment's language, e.g. [уточнить: когда выйдет видео].
- Thanks and praise get a short, warm thank-you; a question gets the answer or the placeholder; criticism gets a calm, non-defensive reply.
- On GitHub, reply as the maintainer: thank, say what happens next or ask for what is missing; never promise a fix date.
- Never mention AI, never sign the reply, no hashtags.
- A comment that is spam, abuse or a bot: return an empty text — the owner will react or delete it instead.
Return the JSON object only."""

SCHEMA = {
    "type": "object",
    "properties": {
        "drafts": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"n": {"type": "integer"}, "text": {"type": "string"}},
                "required": ["n", "text"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["drafts"],
    "additionalProperties": False,
}


# @alice, @some_channel, @some-user (GitHub): a person's handle inside a comment, a reply or a post.
_MENTION = re.compile(r"@[\w-]{2,}")


def _masked(text: str) -> str:
    return _MENTION.sub("@…", text)


def build_prompt(rows: list[dict], examples: list[dict], networks: dict[str, str], shown: Callable[[dict], str]) -> str:
    """The user turn: the owner's replies as examples, then the numbered comments.
    rows are db.awaiting() rows; shown draws a row's text (a picture is «📷 фото»)."""
    parts = []
    if examples:
        parts.append("Examples of the owner's replies:")
        for sample in examples[-EXAMPLES:]:
            parts.append(f"<comment>{_masked(sample['comment'])}</comment>\n<reply>{_masked(sample['reply'])}</reply>")
    else:
        parts.append("No examples of the owner's replies yet.")
    parts.append("\nComments to answer:")
    for n, row in enumerate(rows, 1):
        under = f", under: {_masked(row['context'])}" if row["context"] else ""
        parts.append(f"[{n}] {networks.get(row['network'], row['network'])}{under}\n{_masked(shown(row))}")
    return "\n".join(parts)


def parse(response, count: int) -> dict[int, str]:
    """Draft number (1-based) → text ('' — spam, by the model's word); a cut-off,
    malformed or incomplete answer raises ValueError: a comment left out is not spam."""
    if response.stop_reason == "refusal":
        raise ValueError("the model declined")
    if response.stop_reason == "max_tokens":
        raise ValueError(f"answer cut off at max_tokens={MAX_TOKENS}")
    text = next((b.text for b in response.content if b.type == "text"), "")
    if not text:
        raise ValueError("no text in the answer")
    drafts = {}
    for item in json.loads(text)["drafts"]:
        n = int(item["n"])
        if 1 <= n <= count:
            drafts[n] = str(item["text"]).strip()[:DRAFT_LEN]
    if missing := sorted(set(range(1, count + 1)) - drafts.keys()):
        raise ValueError(f"no draft for {missing}")
    return drafts


async def write(
    client: anthropic.AsyncAnthropic, model: str, prompt: str, count: int,
    on_usage: Callable[[Usage], Awaitable[None]] | None = None,
) -> dict[int, str]:
    """One call: the drafts by number. Raises the SDK's errors and ValueError."""
    response = await client.beta.messages.create(
        model=model,
        max_tokens=MAX_TOKENS,
        system=SYSTEM,
        messages=[{"role": "user", "content": prompt}],
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}},
    )
    if on_usage is not None:
        for usage in classifier.usages(response):
            await on_usage(usage)
    return parse(response, count)

"""Reason enrichment and disclosure judging. User memo and disclosure text are untrusted data."""

import json
import re
from dataclasses import dataclass
from pathlib import Path

from whypoint.judge.llm import LlmClient, LlmError
from whypoint.judge.verify import quote_verified

JUDGE_PROMPT_VERSION = "judge_v1"
ENRICH_PROMPT_VERSION = "enrich_v1"

_PROMPT_DIR = Path(__file__).parent / "prompts"
_LABELS = ["support", "weaken", "unrelated"]
_MAX_KEYWORDS = 8
# One [\s/]* class and [^<>]* (stops at the next '<') keep matching linear on hostile input.
_BLOCK_TAG = re.compile(r"<[\s/]*(?:reason|memo|disclosure_title|disclosure)\b[^<>]*>", re.I)
_MAX_STRIP_PASSES = 50
# Generous safety cap (bodies are already cut to ~8000 chars upstream); shorter text is untouched.
_MAX_WRAP_CHARS = 200_000

JUDGE_SCHEMA = {
    "type": "object",
    "properties": {
        "label": {"type": "string", "enum": _LABELS},
        "quote": {"type": "string"},
        "confidence": {"type": "number"},
        "rationale": {"type": "string"},
    },
    "required": ["label", "quote", "confidence", "rationale"],
    "additionalProperties": False,
}

ENRICH_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "keywords": {"type": "array", "items": {"type": "string"}},
        "weaken_conditions": {"type": "string"},
    },
    "required": ["summary", "keywords", "weaken_conditions"],
    "additionalProperties": False,
}


@dataclass(frozen=True)
class ReasonInput:
    types: list[str]
    memo: str | None
    source_title: str | None
    summary: str | None = None
    keywords: tuple[str, ...] = ()
    weaken_conditions: str | None = None


@dataclass(frozen=True)
class Enrichment:
    summary: str
    keywords: list[str]
    weaken_conditions: str


@dataclass(frozen=True)
class Verdict:
    label: str
    quote: str
    confidence: float
    rationale: str
    quote_verified: bool
    raw_output: str
    input_tokens: int
    output_tokens: int


def load_prompt(name: str) -> str:
    return (_PROMPT_DIR / f"{name}.md").read_text(encoding="utf-8")


def wrap_untrusted(tag: str, text: str) -> str:
    """Wrap text in <tag>…</tag>; remove every block tag (all four, whitespace/attribute tolerant,
    case-insensitive) from the text, repeating until stable so split forgeries like
    '</mem</memo>o>' cannot reassemble. Not HTML-escaped: quotes must match the raw body."""
    text = text[:_MAX_WRAP_CHARS]
    for _ in range(_MAX_STRIP_PASSES):
        cleaned = _BLOCK_TAG.sub("", text)
        if cleaned == text:
            break
        text = cleaned
    else:
        # Still changing after the pass budget: drop every angle bracket so no tag can survive.
        text = text.replace("<", "").replace(">", "")
    return f"<{tag}>{text}</{tag}>"


def _reason_block(reason: ReasonInput) -> str:
    lines = [f"types: {', '.join(reason.types)}"]
    if reason.source_title:
        lines.append(f"source_title: {reason.source_title}")
    if reason.summary:
        lines.append(f"summary: {reason.summary}")
    if reason.keywords:
        lines.append(f"keywords: {', '.join(reason.keywords)}")
    if reason.weaken_conditions:
        lines.append(f"weaken_conditions: {reason.weaken_conditions}")
    return wrap_untrusted("reason", "\n".join(lines))


def _reason_and_memo(reason: ReasonInput) -> str:
    out = _reason_block(reason)
    if reason.memo:
        out += wrap_untrusted("memo", reason.memo)
    return out


def _is_str(v: object) -> bool:
    return isinstance(v, str)


def enrich_reason(llm: LlmClient, model: str, reason: ReasonInput) -> Enrichment:
    result = llm.complete_json(
        model=model,
        system=load_prompt(ENRICH_PROMPT_VERSION),
        user=_reason_and_memo(reason),
        schema=ENRICH_SCHEMA,
    )
    d = result.data
    summary, keywords, weaken = d.get("summary"), d.get("keywords"), d.get("weaken_conditions")
    if not _is_str(summary) or not summary.strip():
        raise LlmError("enrichment summary missing or empty")
    if not isinstance(keywords, list) or not all(_is_str(k) for k in keywords):
        raise LlmError("enrichment keywords malformed")
    if not _is_str(weaken):
        raise LlmError("enrichment weaken_conditions malformed")
    return Enrichment(summary=summary, keywords=keywords[:_MAX_KEYWORDS], weaken_conditions=weaken)


def judge_text(llm: LlmClient, model: str, reason: ReasonInput, title: str, body: str) -> Verdict:
    user = (
        _reason_and_memo(reason)
        + wrap_untrusted("disclosure_title", title)
        + wrap_untrusted("disclosure", body)
    )
    result = llm.complete_json(
        model=model,
        system=load_prompt(JUDGE_PROMPT_VERSION),
        user=user,
        schema=JUDGE_SCHEMA,
    )
    d = result.data
    label, quote, conf, rationale = (
        d.get("label"),
        d.get("quote"),
        d.get("confidence"),
        d.get("rationale"),
    )
    if label not in _LABELS:
        raise LlmError("judge label invalid")
    if not _is_str(quote) or not _is_str(rationale):
        raise LlmError("judge quote/rationale must be strings")
    if isinstance(conf, bool) or not isinstance(conf, int | float) or not 0 <= conf <= 1:
        raise LlmError("judge confidence invalid")
    return Verdict(
        label=label,
        quote=quote,
        confidence=float(conf),
        rationale=rationale,
        quote_verified=quote_verified(quote, body),
        # Parsed dict re-serialized, not the raw model text (the client returns only the dict).
        raw_output=json.dumps(d, ensure_ascii=False),
        input_tokens=result.input_tokens,
        output_tokens=result.output_tokens,
    )

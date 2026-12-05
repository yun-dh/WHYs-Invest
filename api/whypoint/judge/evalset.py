"""Offline eval set: JSONL rows (disclosure x recorded reason) with draft and human labels."""

import json
from dataclasses import dataclass
from pathlib import Path

from whypoint.judge.core import ReasonInput

LABELS = ("support", "weaken", "unrelated")
SPLITS = ("dev", "test")


@dataclass(frozen=True)
class EvalRow:
    id: str
    split: str  # "dev" | "test"
    reason: ReasonInput
    title: str
    body: str
    draft_label: str | None
    draft_quote: str | None
    human_label: str | None
    reviewed: bool


def _label(value: object, field: str, lineno: int) -> str | None:
    if value is None:
        return None
    if value not in LABELS:
        raise ValueError(f"line {lineno}: invalid {field} {value!r}")
    return value


def _parse(obj: object, lineno: int) -> EvalRow:
    if not isinstance(obj, dict):
        raise ValueError(f"line {lineno}: expected a JSON object")
    try:
        split = obj["split"]
        if split not in SPLITS:
            raise ValueError(f"line {lineno}: invalid split {split!r}")
        r = obj["reason"]
        reason = ReasonInput(
            types=list(r["types"]),
            memo=r.get("memo"),
            source_title=r.get("source_title"),
            summary=r.get("summary"),
            keywords=tuple(r.get("keywords") or ()),
            weaken_conditions=r.get("weaken_conditions"),
        )
        return EvalRow(
            id=str(obj["id"]),
            split=split,
            reason=reason,
            title=obj["title"],
            body=obj["body"],
            draft_label=_label(obj.get("draft_label"), "draft_label", lineno),
            draft_quote=obj.get("draft_quote"),
            human_label=_label(obj.get("human_label"), "human_label", lineno),
            reviewed=bool(obj.get("reviewed", False)),
        )
    except (KeyError, TypeError, AttributeError) as e:
        raise ValueError(f"line {lineno}: malformed row ({type(e).__name__}: {e})") from None


def load_rows(path: Path) -> list[EvalRow]:
    rows: list[EvalRow] = []
    with Path(path).open(encoding="utf-8") as f:
        for lineno, line in enumerate(f, start=1):
            if not line.strip():
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError as e:
                raise ValueError(f"line {lineno}: malformed JSON ({e.msg})") from None
            rows.append(_parse(obj, lineno))
    return rows


def usable(rows: list[EvalRow], split: str) -> list[EvalRow]:
    return [r for r in rows if r.reviewed and r.human_label is not None and r.split == split]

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
        reviewed = obj.get("reviewed", False)
        if not isinstance(reviewed, bool):
            raise ValueError(f"line {lineno}: reviewed must be true/false")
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
            reviewed=reviewed,
        )
    except (KeyError, TypeError, AttributeError) as e:
        raise ValueError(f"line {lineno}: malformed row ({type(e).__name__}: {e})") from None


def _load_numbered(path: Path) -> list[tuple[int, EvalRow]]:
    rows: list[tuple[int, EvalRow]] = []
    with Path(path).open(encoding="utf-8") as f:
        for lineno, line in enumerate(f, start=1):
            if not line.strip():
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError as e:
                raise ValueError(f"line {lineno}: malformed JSON ({e.msg})") from None
            rows.append((lineno, _parse(obj, lineno)))
    return rows


def load_rows(path: Path) -> list[EvalRow]:
    return [row for _, row in _load_numbered(path)]


def load_dir(path: Path) -> list[EvalRow]:
    """Load every *.jsonl under path (sorted, items.jsonl skipped). Errors name the file; an id
    repeated within or across files (e.g. a dev/test split leak) is rejected."""
    rows: list[EvalRow] = []
    seen: dict[str, str] = {}
    for file in sorted(Path(path).glob("*.jsonl")):
        if file.name == "items.jsonl":  # unlabeled export, not part of the eval set
            continue
        try:
            numbered = _load_numbered(file)
        except ValueError as e:
            raise ValueError(f"{file.name}: {e}") from None
        for lineno, row in numbered:
            where = f"{file.name}:{lineno}"
            if row.id in seen:
                raise ValueError(f"duplicate id {row.id!r} at {seen[row.id]} and {where}")
            seen[row.id] = where
            rows.append(row)
    return rows


def usable(rows: list[EvalRow], split: str) -> list[EvalRow]:
    return [r for r in rows if r.reviewed and r.human_label is not None and r.split == split]

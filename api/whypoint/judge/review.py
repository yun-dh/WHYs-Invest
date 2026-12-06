"""Blind review sheet for the eval set: draft labels are hidden, human labels are merged back."""

import json
import os
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from whypoint.judge.evalset import LABELS, SPLITS

_HEAD_CHARS = 1200
_SECTION = re.compile(r"^## (\S+)[ \t]*$", re.M)
_LABEL = re.compile(r"^label:[ \t]*(\S*)[ \t]*$", re.M)

_INTRO = """# 평가셋 검수 시트

각 항목 아래 `label:` 뒤에 `support`, `weaken`, `unrelated` 중 하나를 적습니다.
- support: 공시가 이유의 조건을 뒷받침하는 사실을 담고 있다.
- weaken: 공시가 이유의 조건을 훼손하는 사실을 명시적으로 담고 있다.
- unrelated: 관련이 없거나, 관련 여부를 공시 본문만으로 확인할 수 없다. 확신이 없으면 이것.
초안 라벨은 일부러 숨겼습니다. 먼저 직접 판단하고, 비워 둔 항목은 반영되지 않습니다.
다 적으면 `eval/review.py apply`로 합칩니다. 시트는 실제 공시 본문이 들어 있는 로컬 파일입니다.
"""


def data_files(data_dir: Path) -> list[Path]:
    return sorted(p for p in data_dir.glob("*.jsonl") if p.name != "items.jsonl")


def _read(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def _block(row: dict) -> str:
    reason = row["reason"]
    body = row["body"]
    head, rest = body[:_HEAD_CHARS], body[_HEAD_CHARS:]
    lines = [
        f"## {row['id']}",
        f"- 이유 유형: {', '.join(reason['types'])}",
        f"- 이유(memo): {reason.get('memo') or ''}",
        f"- 공시 제목: {row['title']}",
        f"- 공시 본문 (총 {len(body)}자):",
        "",
        f"> {head}",
        "",
    ]
    if rest:
        lines += ["<details><summary>나머지 본문</summary>", "", rest, "", "</details>", ""]
    lines += ["label:", ""]
    return "\n".join(lines)


def make_sheet(
    data_dir: Path, out_path: Path, split: str | None = None, first: tuple[str, ...] = ()
) -> int:
    """Write a sheet of the unreviewed rows (optionally one split); returns the row count.

    `first` ids go to the top in the order given (the rest keep file order). The order only
    reflects what you pass, never the draft label, so it does not leak the answer.
    """
    if split is not None and split not in SPLITS:
        raise ValueError(f"invalid split {split!r}")
    rows = [
        r
        for p in data_files(data_dir)
        for r in _read(p)
        if not r.get("reviewed") and (split is None or r["split"] == split)
    ]
    rank = {i: n for n, i in enumerate(first)}
    rows.sort(key=lambda r: rank.get(r["id"], len(rank)))  # stable: others keep file order
    out_path.write_text(_INTRO + "\n" + "\n".join(_block(r) for r in rows), encoding="utf-8")
    return len(rows)


@dataclass(frozen=True)
class ApplyResult:
    updated: int
    unlabeled: int
    already_reviewed: int


def apply_sheet(data_dir: Path, sheet_path: Path) -> ApplyResult:
    """Copy filled labels into human_label and set reviewed=true. All-or-nothing on errors."""
    text = sheet_path.read_text(encoding="utf-8")
    marks = list(_SECTION.finditer(text))
    labels: dict[str, str] = {}
    unlabeled = 0
    errors: list[str] = []
    for i, m in enumerate(marks):
        section = text[m.end() : marks[i + 1].start() if i + 1 < len(marks) else len(text)]
        found = _LABEL.findall(section)
        value = found[-1] if found else ""  # a "label:" line inside body text cannot win
        if not value:
            unlabeled += 1
        elif value not in LABELS:
            errors.append(f"{m.group(1)}: invalid label {value!r}")
        else:
            labels[m.group(1)] = value

    files = {p: _read(p) for p in data_files(data_dir)}
    known = {r["id"] for rows in files.values() for r in rows}
    errors += [f"{i}: id not in data files" for i in labels if i not in known]
    if errors:
        raise ValueError("; ".join(errors))

    updated = already = 0
    for path, rows in files.items():
        changed = False
        for r in rows:
            if r["id"] not in labels:
                continue
            if r.get("reviewed"):
                already += 1
                continue
            r["human_label"] = labels[r["id"]]
            r["reviewed"] = True
            updated += 1
            changed = True
        if changed:
            tmp = path.with_suffix(".tmp")
            tmp.write_text(
                "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8"
            )
            os.replace(tmp, path)
    return ApplyResult(updated, unlabeled, already)


def agreement_report(data_dir: Path) -> str:
    """Draft vs human disagreement over reviewed rows, per split and as a confusion count."""
    reviewed = [
        r
        for p in data_files(data_dir)
        for r in _read(p)
        if r.get("reviewed") and r.get("human_label")
    ]
    total = sum(1 for p in data_files(data_dir) for _ in _read(p))
    lines = [f"reviewed {len(reviewed)}/{total}"]
    for split in SPLITS:
        rows = [r for r in reviewed if r["split"] == split and r.get("draft_label")]
        if rows:
            diff = sum(r["draft_label"] != r["human_label"] for r in rows)
            lines.append(f"{split}: draft != human {diff}/{len(rows)} ({diff / len(rows):.0%})")
    changes = Counter(
        (r["draft_label"], r["human_label"])
        for r in reviewed
        if r.get("draft_label") and r["draft_label"] != r["human_label"]
    )
    for (draft, human), n in sorted(changes.items()):
        lines.append(f"  draft {draft} -> human {human}: {n}")
    return "\n".join(lines)

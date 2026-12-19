"""Plan 6 audit: dev-only loader, fixed-seed partition, row builders."""

import hashlib
import json
from collections.abc import Iterable
from pathlib import Path

from whypoint.judge.evalset import LABELS

SEED = "plan6-2026-12-19"


def hash_order(ids: Iterable[str], salt: str) -> list[str]:
    return sorted(ids, key=lambda i: hashlib.sha256(f"{SEED}:{salt}:{i}".encode()).hexdigest())


def read_jsonl(path: Path) -> list[dict]:
    with Path(path).open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def write_jsonl(path: Path, rows: Iterable[dict]) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with Path(path).open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def load_dev(data_dir: Path) -> list[dict]:
    """Keep only reviewed dev rows with a human label; each line is checked first."""
    out: list[dict] = []
    for file in sorted(Path(data_dir).glob("*.jsonl")):
        if file.name == "items.jsonl":
            continue
        with file.open(encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                obj = json.loads(line)
                if (isinstance(obj, dict) and obj.get("split") == "dev"
                        and obj.get("reviewed") is True and obj.get("human_label") in LABELS):
                    out.append(obj)
    return out


def make_split(rows: list[dict]) -> dict:
    holdout: list[str] = []
    for label in LABELS:
        ids = [r["id"] for r in rows if r["human_label"] == label]
        holdout += hash_order(ids, "split")[: round(0.3 * len(ids))]
    hs = set(holdout)
    return {"seed": SEED, "tuning": sorted(r["id"] for r in rows if r["id"] not in hs),
            "holdout": sorted(holdout)}


def to_original(row: dict, partition: str) -> dict:
    return {**row, "source_id": row["id"], "disclosure_source_id": None, "family": "orig",
            "expected": None, "partition": partition, "tags": {}, "synthetic": False}


def make_row(base: dict, *, id: str, family: str, expected: str | None, partition: str,
             source_id: str, reason: dict | None = None, title: str | None = None,
             body: str | None = None, disclosure_source_id: str | None = None,
             tags: dict | None = None) -> dict:
    return {"id": id, "split": base["split"],
            "reason": reason if reason is not None else base["reason"],
            "title": title if title is not None else base["title"],
            "body": body if body is not None else base["body"],
            "draft_label": None, "draft_quote": None, "human_label": None, "reviewed": False,
            "source_id": source_id, "disclosure_source_id": disclosure_source_id, "family": family,
            "expected": expected, "partition": partition, "tags": tags or {}, "synthetic": True}


def split_by_partition(records: list[dict], rows: list[dict]) -> dict[str, list[dict]]:
    """Route result lines to the partition of their input row; an unknown id is an error."""
    part = {r["id"]: r["partition"] for r in rows}
    out: dict[str, list[dict]] = {"tuning": [], "holdout": []}
    for rec in records:
        if rec["id"] not in part:
            raise ValueError("result id not in input rows")
        out[part[rec["id"]]].append(rec)
    return out

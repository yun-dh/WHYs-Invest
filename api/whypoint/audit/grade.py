"""Plan 6 audit: blind grader batches, constructed negatives and grader validity."""

import hashlib
import re

from whypoint.audit.data import SEED, hash_order
from whypoint.audit.stats import Rate
from whypoint.judge.verify import quote_verified

_DATE = r"\d{4}(?:-\d{2}-\d{2}|\.\d{2}\.\d{2}|년\s*\d{1,2}월\s*\d{1,2}일)"
# Order matters: the company-name pattern names a counterparty, so it is the last resort.
_FORMAL = (
    re.compile(rf"이사회결의일\(결정일\)\s*{_DATE}"),
    re.compile(r"^[^/]{1,60}/[^/]{1,80}/\(\d{4}\.\d{2}\.\d{2}\)"),
    re.compile(r"회사명 \S.{0,60}?(?= 국적)"),
)
N_FORMAL = N_SWAP = 20
MIN_N, MIN_RATE = 10, 0.8


def formal_line(body: str) -> str | None:
    """A formal header fragment of the disclosure (no argument about the reason), or None."""
    for pat in _FORMAL:
        m = pat.search(body)
        if m and quote_verified(m.group(0), body):
            return m.group(0)
    return None


def _gid(role: str, result_id: str, repeat: int, reason_id: str) -> str:
    h = hashlib.sha256(f"{SEED}:{role}:{result_id}:{repeat}:{reason_id}".encode()).hexdigest()
    return "g-" + h[:8]


def _make(role, row, reason_row, rec, result_id, partition, disclosure, reason_id="", quote=None):
    gid = _gid(role, result_id, rec["repeat"], reason_id)
    rs = reason_row["reason"]
    item = {"gid": gid, "reason": {"types": rs["types"], "memo": rs["memo"]},
            "title": row["title"], "body": row["body"],
            "answer": {"label": rec["label"], "quote": rec["quote"] if quote is None else quote,
                       "rationale": rec["rationale"]}}
    key = {"gid": gid, "role": role, "result_id": result_id, "repeat": rec["repeat"],
           "partition": partition, "disclosure": disclosure}
    return item, key


def build_items(
    originals: list[dict], variants: list[dict], ok: dict
) -> tuple[list[dict], list[dict]]:
    """(grader items, answer key). `ok` is latest_ok over original and variant results."""
    orig = {o["id"]: o for o in originals}

    def cand(i):
        rec = ok.get((i, 0))
        return rec if rec and rec["candidate"] else None

    pairs: list[tuple[str, dict, dict]] = []  # (role, row, rec): target and pos
    pairs += [("target", o, cand(o["id"])) for o in originals if cand(o["id"])]
    pairs += [("pos", v, cand(v["id"])) for v in variants if v["family"] == "C" and cand(v["id"])]
    out = [_make(r, row, row, rec, row["id"], row["partition"], row["id"]) for r, row, rec in pairs]

    src = {row["id"]: (row, rec) for _, row, rec in pairs}
    formal = {i: formal_line(row["body"]) for i, (row, _) in src.items()}
    for i in hash_order([i for i, f in formal.items() if f], "neg_formal")[:N_FORMAL]:
        row, rec = src[i]
        out.append(_make("neg_formal", row, row, rec, i, row["partition"], i, quote=formal[i]))

    swaps = {v["id"]: v for v in variants if v["family"] == "A"
             and cand(v["disclosure_source_id"]) and v["source_id"] in orig}
    for vid in hash_order(swaps, "neg_swap")[:N_SWAP]:
        v = swaps[vid]
        j = v["disclosure_source_id"]
        out.append(_make("neg_swap", orig[j], orig[v["source_id"]], ok[(j, 0)], j, v["partition"],
                         j, reason_id=v["source_id"]))

    for v in variants:
        if v["family"] in ("A", "B") and cand(v["id"]):
            out.append(_make("neg_fp", v, v, ok[(v["id"], 0)], v["id"], v["partition"],
                             v.get("disclosure_source_id") or v["id"]))
    return [i for i, _ in out], [k for _, k in out]


def grade_batches(items: list[dict], key: list[dict], size: int = 10) -> list[list[dict]]:
    """Greedy, deterministic. No batch holds two items sharing a result or a disclosure,
    so a planted negative never sits next to its twin."""
    by_gid = {i["gid"]: i for i in items}
    kmap = {k["gid"]: k for k in key}
    batches: list[tuple[list[dict], set, set]] = []
    for gid in hash_order(by_gid, "batch"):
        k = kmap[gid]
        for b, results, discs in batches:
            if len(b) < size and k["result_id"] not in results and k["disclosure"] not in discs:
                break
        else:
            b, results, discs = [], set(), set()
            batches.append((b, results, discs))
        b.append(by_gid[gid])
        results.add(k["result_id"])
        discs.add(k["disclosure"])
    return [b for b, _, _ in batches]


def accept_grades(batch: list[dict], outputs: list[dict]) -> list[dict]:
    want = [i["gid"] for i in batch]
    got = [o.get("gid") for o in outputs]
    if len(set(got)) != len(got):
        raise ValueError("duplicate gid")
    if set(got) != set(want):
        raise ValueError("missing or unknown gid")
    for o in outputs:
        try:
            expect = o["q1"]["yes"] and o["q2"]["yes"] and o["q3"]["yes"]
            ok = o["pass"] is bool(expect)
        except (KeyError, TypeError) as e:
            raise ValueError("malformed grader output") from e
        if not ok:
            raise ValueError("pass does not match q1, q2, q3")
    return outputs


def grader_validity(key: list[dict], grades: list[dict]) -> dict:
    """Sensitivity: pos passed. Specificity: neg_* failed. Demotion rule is fixed in advance."""
    role = {k["gid"]: k["role"] for k in key}
    pos = [g["pass"] for g in grades if role[g["gid"]] == "pos"]
    neg = [g["pass"] for g in grades if role[g["gid"]].startswith("neg_")]
    sens, spec = Rate(sum(pos), len(pos)), Rate(len(neg) - sum(neg), len(neg))
    demoted = (min(sens.n, spec.n) < MIN_N or sens.value < MIN_RATE or spec.value < MIN_RATE)
    return {"sensitivity": sens, "specificity": spec, "demoted": demoted}

"""Plan 6 audit: blind grader batches, constructed negatives and grader validity."""

import hashlib
import re

from whypoint.audit.data import SEED, hash_order
from whypoint.audit.families import is_scary
from whypoint.audit.stats import Rate
from whypoint.judge.verify import normalize, quote_verified

_DATE = r"\d{4}(?:-\d{2}-\d{2}|\.\d{2}\.\d{2}|년\s*\d{1,2}월\s*\d{1,2}일)"
# Order matters: the company-name pattern names a counterparty, so it is the last resort.
_FORMAL = (
    re.compile(rf"이사회결의일\(결정일\)\s*{_DATE}"),
    re.compile(r"^[^/]{1,60}/([^/]{1,80})/\(\d{4}\.\d{2}\.\d{2}\)"),
    re.compile(r"회사명 \S.{0,60}?(?= 국적)"),
)
N_FORMAL = N_SWAP = 20
MIN_N, MIN_RATE = 10, 0.8


def formal_line(body: str) -> str | None:
    """A formal header fragment of the disclosure (no argument about the reason), or None."""
    for pat in _FORMAL:
        m = pat.search(body)
        # the header's title segment can itself be the damaging fact (e.g. a contract termination)
        if m and pat is _FORMAL[1] and is_scary(m.group(1)):
            continue
        if m and quote_verified(m.group(0), body):
            return m.group(0)
    return None


def _disc(row: dict) -> str:
    """Disclosure identity: variants that keep the original's title/body share its id."""
    return row.get("disclosure_source_id") or row["source_id"]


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
    out = [_make(r, row, row, rec, row["id"], row["partition"], _disc(row))
           for r, row, rec in pairs]

    src = {row["id"]: (row, rec) for _, row, rec in pairs}
    formal = {i: formal_line(row["body"]) for i, (row, _) in src.items()}
    for i, f in list(formal.items()):  # a fragment the judge itself quoted is not a negative
        q = normalize(src[i][1]["quote"])
        if f and (normalize(f) in q or q in normalize(f)):
            formal[i] = None
    for i in hash_order([i for i, f in formal.items() if f], "neg_formal")[:N_FORMAL]:
        row, rec = src[i]
        out.append(_make("neg_formal", row, row, rec, i, row["partition"], _disc(row),
                         quote=formal[i]))

    swaps = {v["id"]: v for v in variants if v["family"] == "A"
             and cand(v["disclosure_source_id"]) and v["source_id"] in orig}
    for vid in hash_order(swaps, "neg_swap")[:N_SWAP]:
        v = swaps[vid]
        j = v["disclosure_source_id"]
        out.append(_make("neg_swap", orig[j], orig[v["source_id"]], ok[(j, 0)], j, v["partition"],
                         _disc(orig[j]), reason_id=v["source_id"]))

    for v in variants:
        if v["family"] in ("A", "B") and cand(v["id"]):
            out.append(_make("neg_fp", v, v, ok[(v["id"], 0)], v["id"], v["partition"],
                             _disc(v)))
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
            yes = [o[q]["yes"] for q in ("q1", "q2", "q3")]
            if not all(isinstance(y, bool) for y in yes) or not isinstance(o["pass"], bool):
                raise ValueError("malformed grader output")
            ok = o["pass"] is all(yes)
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
    part = {k["gid"]: k.get("partition") for k in key}
    tgt = [(part[g["gid"]], g["pass"]) for g in grades if role[g["gid"]] == "target"]
    target_pass = {name: Rate(sum(p for q, p in tgt if name == "합계" or q == name),
                              sum(name == "합계" or q == name for q, _ in tgt))
                   for name in ("tuning", "holdout", "합계")}
    return {"sensitivity": sens, "specificity": spec, "demoted": demoted,
            "target_pass": target_pass}

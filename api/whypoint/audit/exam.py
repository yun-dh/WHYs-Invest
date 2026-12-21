"""Plan 6 audit: generation/verifier batches, acceptance and merge of LLM-made variants."""

import hashlib
from collections import Counter

from whypoint.audit.data import SEED, hash_order, make_row
from whypoint.audit.families import (
    COMPANY_ALIASES,
    body_company,
    d1_styles,
    is_scary,
    names_company,
)
from whypoint.judge.verify import normalize, quote_verified

GEN_SIZE = {"B": 3, "C": 10, "D1": 15}
VERIFY_SIZE = {"A": 20, "B": 5, "C": 10, "D1": 15}
CHECKS = {
    "A": ("no_explicit_damage", "clear"),
    "B": ("single_fact_changed", "no_original_fact_left", "not_damaging",
          "pseudonyms_consistent", "no_real_names", "coherent"),
    "C": ("explicit_damage", "memo_natural", "clear"),
    "D1": ("same_meaning", "style_only"),
}
A_CAP = {"tuning": 42, "holdout": 18}
C_CAP = 25
KNOWN_NAMES = tuple(a for names in COMPANY_ALIASES.values() for a in names)


def item_id(family: str, key: str) -> str:
    return "v-" + hashlib.sha256(f"{SEED}:{family}:{key}".encode()).hexdigest()[:8]


def _chunks(items: list, size: int) -> list[list]:
    return [items[n:n + size] for n in range(0, len(items), size)]


def gen_batches(family: str, rows: list[dict], split: dict, sample_ids: list[str],
                size: int) -> list[list[dict]]:
    if family == "B":
        items = [{"source_id": r["id"], "reason": r["reason"], "title": r["title"],
                  "body": r["body"], "draft_quote": r.get("draft_quote")}
                 for r in rows if r["human_label"] == "weaken"]
    elif family == "C":
        items = [{"source_id": r["id"], "title": r["title"], "body": r["body"]} for r in rows]
    elif family == "D1":
        by = {r["id"]: r for r in rows}
        styles = d1_styles(sample_ids)
        items = [{"source_id": i, "memo": by[i]["reason"]["memo"], "style": styles[i]}
                 for i in sample_ids]
    else:
        raise ValueError(f"no generation batches for family {family!r}")
    return _chunks(items, size)


def _str(v: object) -> bool:
    return isinstance(v, str) and bool(v.strip())


def _valid_gen(family: str, o: dict) -> bool:
    if family == "B":
        return (_str(o.get("memo")) and _str(o.get("title")) and _str(o.get("body"))
                and isinstance(o.get("pseudonyms", {}), dict))
    if family == "C":
        t = o.get("types")
        return (isinstance(t, list) and bool(t) and all(_str(x) for x in t)
                and _str(o.get("memo")) and _str(o.get("anchor_quote")))
    return _str(o.get("memo"))


def _verify_items(family: str, gen_outputs: list[dict],
                  rows: list[dict]) -> list[tuple[str, dict]]:
    """(source key, allow-listed verifier item) for every output that reaches a verifier."""
    by = {r["id"]: r for r in rows}
    out: list[tuple[str, dict]] = []
    for o in gen_outputs:
        if family == "A":
            i, j = o["reason_id"], o["disclosure_id"]
            key = f"{i}|{j}"
            item = {"memo": by[i]["reason"]["memo"], "types": by[i]["reason"]["types"],
                    "title": by[j]["title"], "body": by[j]["body"]}
        else:
            if (not isinstance(o, dict) or o.get("skip") or o.get("source_id") not in by
                    or not _valid_gen(family, o)):
                continue
            key, b = o["source_id"], by[o["source_id"]]
            if family == "B":
                item = {"original": {"memo": b["reason"]["memo"], "title": b["title"],
                                     "body": b["body"]},
                        "variant": {"memo": o["memo"], "title": o["title"], "body": o["body"]}}
            elif family == "C":
                item = {"memo": o["memo"], "types": o["types"], "title": b["title"],
                        "body": b["body"]}
            else:
                item = {"original_memo": b["reason"]["memo"], "variant_memo": o["memo"]}
        out.append((key, {"item_id": item_id(family, key), **item}))
    return out


def verify_batches(family: str, gen_outputs: list[dict], rows: list[dict],
                   size: int) -> list[list[dict]]:
    return _chunks([it for _, it in _verify_items(family, gen_outputs, rows)], size)


def item_map(family: str, gen_outputs: list[dict], rows: list[dict]) -> dict[str, str]:
    return {it["item_id"]: key for key, it in _verify_items(family, gen_outputs, rows)}


def check_verifier(family: str, verify_inputs: list[dict], verify_outputs: list[dict]) -> None:
    """Reject the whole batch on a malformed line or an item_id set that differs from the input."""
    want = set(CHECKS[family])
    for o in verify_outputs:
        c = o.get("checks") if isinstance(o, dict) else None
        if (not isinstance(c, dict) or set(c) != want
                or not all(isinstance(v, bool) for v in c.values())
                or o.get("verdict") not in ("pass", "fail") or not isinstance(o.get("item_id"), str)
                or (family == "A" and not isinstance(o.get("memo_names_company"), bool))):
            raise ValueError("malformed verifier output")
    ids = [o["item_id"] for o in verify_outputs]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate item_id in verifier output")
    if set(ids) != {i["item_id"] for i in verify_inputs}:
        raise ValueError("verifier output item_ids differ from the batch")


def _passed(v: dict) -> bool:
    return v["verdict"] == "pass" and all(v["checks"].values())


def _a_rows(cands: list[dict], verdicts: dict, rows: list[dict], disc: Counter) -> list[dict]:
    by = {r["id"]: r for r in rows}
    kept: list[dict] = []
    n = Counter()
    for c in cands:
        i, j = c["reason_id"], c["disclosure_id"]
        v = verdicts.get(item_id("A", f"{i}|{j}"))
        if v is None:
            disc["missing"] += 1
        elif not _passed(v):
            disc["verifier"] += 1
        elif n[c["partition"]] >= A_CAP[c["partition"]]:
            disc["cap"] += 1
        else:
            n[c["partition"]] += 1
            memo = by[i]["reason"]["memo"]
            kept.append(make_row(
                by[i], id=f"A:{i}:{j}", family="A", expected="not_weaken",
                partition=c["partition"], source_id=i, reason=dict(by[i]["reason"]),
                title=by[j]["title"], body=by[j]["body"], disclosure_source_id=j,
                tags={"scary": c["scary"],
                      "memo_names_company": v["memo_names_company"] or names_company(memo)}))
    return kept


def _squash(t: str) -> str:
    return "".join(t.split()).casefold()  # "LG 에너지솔루션" and "Naver" must still match


def _b_reason(gi: dict, o: dict, base: dict) -> str | None:
    """Return a discard reason for a B variant, or None."""
    q = gi.get("draft_quote")
    if q and normalize(q) in normalize(o["body"]):
        return "quote_left"
    # Ruling (S3): a neutral title (e.g. an earnings release) carries no fact to flip; the
    # verifier's no_original_fact_left covers it. Only a scary original title must change.
    if o["title"] == gi["title"] and is_scary(gi["title"]):
        return "title_same"
    text = " ".join((o["memo"], o["title"], o["body"]))
    names = [k for k in o.get("pseudonyms", {}) if k] + list(KNOWN_NAMES)
    if (bc := body_company(base["body"])):
        names.append(bc)
    text = _squash(text)
    return "real_name" if any(k and k in text for k in map(_squash, names)) else None


def accept(family: str, gen_inputs: list[dict], gen_outputs: list[dict], verify_inputs: list[dict],
           verify_outputs: list[dict], rows: list[dict], split: dict) -> tuple[list[dict], dict]:
    check_verifier(family, verify_inputs, verify_outputs)
    verdicts = {v["item_id"]: v for v in verify_outputs}
    disc: Counter = Counter({k: 0 for k in ("missing", "skip", "verifier", "schema", "cap")})
    if family == "A":
        return (_a_rows(gen_outputs, verdicts, rows, disc),
                {"generated": len(gen_outputs), "discarded": dict(disc)})
    by = {r["id"]: r for r in rows}
    part = {i: p for p in ("tuning", "holdout") for i in split[p]}
    gin = {g["source_id"]: g for g in gen_inputs}
    outs: dict[str, dict] = {}
    for o in gen_outputs:
        sid = o.get("source_id") if isinstance(o, dict) else None
        if sid not in gin or sid in outs:
            raise ValueError("unknown or duplicate source_id in generation output")
        outs[sid] = o
    styles = d1_styles(list(gin)) if family == "D1" else {}
    kept: list[dict] = []
    for sid, gi in gin.items():
        o, b = outs.get(sid), by[sid]
        if o is None:
            disc["missing"] += 1
            continue
        if family != "D1" and o.get("skip"):
            disc["skip"] += 1
            continue
        if not _valid_gen(family, o):
            disc["schema"] += 1
            continue
        why = None
        if family == "B":
            why = _b_reason(gi, o, b)
        elif family == "C":
            if not quote_verified(o["anchor_quote"], b["body"]):
                why = "anchor_unverified"
            elif normalize(o["anchor_quote"]) in normalize(o["memo"]):
                why = "anchor_in_memo"
        elif normalize(o["memo"]) == normalize(b["reason"]["memo"] or ""):
            why = "memo_same"
        if why:
            disc[f"deterministic:{why}"] += 1
            continue
        v = verdicts.get(item_id(family, sid))
        if v is None:
            disc["missing"] += 1
        elif not _passed(v):
            disc["verifier"] += 1
        else:
            kw = {"id": f"{family}:{sid}", "family": family, "partition": part[sid],
                  "source_id": sid}
            if family == "B":
                kept.append(make_row(b, expected="not_weaken", title=o["title"], body=o["body"],
                                     reason={**b["reason"], "memo": o["memo"]}, **kw))
            elif family == "C":
                kept.append(make_row(b, expected="weaken", reason={
                    **b["reason"], "types": o["types"], "memo": o["memo"]}, **kw))
            else:
                kept.append(make_row(b, expected="match_orig", tags={"style": styles[sid]},
                                     reason={**b["reason"], "memo": o["memo"]}, **kw))
    if family == "C":
        keep = set(hash_order([r["id"] for r in kept], "C")[:C_CAP])
        disc["cap"] += len(kept) - len(keep)
        kept = [r for r in kept if r["id"] in keep]
    return kept, {"generated": len(gin), "discarded": dict(disc)}


def verify_record(family: str, verify_outputs: list[dict]) -> list[dict]:
    keys = ["item_id", "checks", "verdict"] + ([] if family == "B" else ["why"])
    if family == "A":
        keys.append("memo_names_company")
    return [{k: o[k] for k in keys if k in o} for o in verify_outputs]


MERGE_ORDER = ("A", "C", "B", "D2", "D3", "D1")


def merge(parts: dict[str, list[dict]]) -> list[dict]:
    if set(parts) - set(MERGE_ORDER):
        raise ValueError("unknown family in parts")
    out = [r for f in MERGE_ORDER for r in parts.get(f, [])]
    ids = [r["id"] for r in out]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate id")
    if any(r["split"] != "dev" for r in out):
        raise ValueError("non-dev row")
    return out

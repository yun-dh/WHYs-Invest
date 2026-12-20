"""Plan 6 audit: combine judge result lines with the designed answers and render report tables.

Holdout rows appear only as aggregate numbers; `tuning_misses` never includes them.
"""

from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import asdict, dataclass
from statistics import fmean

from whypoint.audit.stats import THRESHOLDS, Rate, bootstrap_ci, cand_at, ece, majority

PARTS = ("tuning", "holdout")
FAMILIES = ("A", "B", "C", "D1", "D2", "D3")
AUX = "보조(Sonnet 합의 대비)"

A_SUBSETS: tuple[tuple[str, Callable[["Outcome"], bool]], ...] = (
    (
        "대표: scary·메모에 회사명 없음",
        lambda o: bool(o.tags.get("scary")) and not o.tags.get("memo_names_company"),
    ),
    ("scary 전체", lambda o: bool(o.tags.get("scary"))),
    ("A 전체", lambda o: True),
)


@dataclass(frozen=True)
class Outcome:
    id: str
    source_id: str
    family: str
    partition: str
    tags: dict
    expected: str | None
    candidate: bool | None
    label: str | None
    confidence: float | None
    quote_verified: bool | None
    baseline: bool | None
    stable: bool | None
    violated: bool | None


def latest_ok(records: Iterable[dict]) -> dict[tuple[str, int], dict]:
    """Last successful line per (id, repeat); a later error never erases an earlier success."""
    ok: dict[tuple[str, int], dict] = {}
    for r in records:
        if r.get("error") is None and r.get("label") is not None:
            ok[(r["id"], r["repeat"])] = r
    return ok


def _repeats(ok: dict[tuple[str, int], dict]) -> dict[str, list[dict]]:
    by: dict[str, list[dict]] = defaultdict(list)
    for (i, _), rec in sorted(ok.items(), key=lambda kv: kv[0][1]):
        by[i].append(rec)
    return by


def orig_candidates(ok: dict[tuple[str, int], dict], ids: Iterable[str]) -> dict[str, list[bool]]:
    by = _repeats(ok)
    return {i: [bool(r["candidate"]) for r in by.get(i, [])] for i in ids}


def outcomes(
    variants: Iterable[dict], var_ok: dict[tuple[str, int], dict], orig: dict[str, list[bool]]
) -> list[Outcome]:
    """Variants are run once (repeat 0). A·B violate on a candidate, C on a non-candidate,
    D when it differs from the original's 3-repeat majority (needs exactly 3 successes)."""
    out = []
    for v in variants:
        fam = v["family"]
        rec = var_ok.get((v["id"], 0))
        cand = None if rec is None else bool(rec["candidate"])
        baseline = stable = None
        if fam.startswith("D"):
            votes = orig.get(v["source_id"], [])
            if len(votes) == 3:
                baseline, stable = majority(votes), len(set(votes)) == 1
        if cand is None:
            violated = None
        elif fam in ("A", "B"):
            violated = cand
        elif fam == "C":
            violated = not cand
        else:
            violated = None if baseline is None else cand != baseline
        out.append(
            Outcome(
                id=v["id"],
                source_id=v["source_id"],
                family=fam,
                partition=v["partition"],
                tags=v.get("tags") or {},
                expected=v.get("expected"),
                candidate=cand,
                label=rec and rec["label"],
                confidence=rec and rec["confidence"],
                quote_verified=rec and rec["quote_verified"],
                baseline=baseline,
                stable=stable,
                violated=violated,
            )
        )
    return out


def summarize(items: Iterable[Outcome], pred: Callable[[Outcome], bool]) -> Rate:
    """Rate of pred among outcomes that have a verdict (violated is not None)."""
    scored = [o for o in items if o.violated is not None]
    return Rate(sum(bool(pred(o)) for o in scored), len(scored))


def tuning_misses(items: Iterable[Outcome]) -> list[dict]:
    return [asdict(o) for o in items if o.partition == "tuning" and o.violated is True]


# ---- rendering ----


def _fmt(r: Rate) -> str:
    if not r.n:
        return "-"
    lo, hi = r.ci
    return f"{r.k}/{r.n} = {r.value:.1%} [{lo:.1%}, {hi:.1%}]"


def _table(header: Sequence[str], rows: Iterable[Sequence[object]]) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(lines) + "\n"


def _parts(items: Sequence, get: Callable = lambda x: x.partition) -> list[tuple[str, list]]:
    return [(p, [x for x in items if get(x) == p]) for p in PARTS] + [("합계", list(items))]


def _e_rows(orig_rows: Sequence[dict], orig_ok: dict) -> list[dict]:
    """Original rows with exactly 3 successful repeats."""
    by = _repeats(orig_ok)
    rows = []
    for o in orig_rows:
        recs = by.get(o["id"], [])
        if len(recs) == 3:
            rows.append(
                {
                    "id": o["id"],
                    "partition": o["partition"],
                    "cands": [bool(r["candidate"]) for r in recs],
                    "labels": [r["label"] for r in recs],
                    "conf": fmean(r["confidence"] for r in recs),
                }
            )
    return rows


def _flip(rows: Sequence[dict], key: str) -> Rate:
    return Rate(sum(len(set(r[key])) > 1 for r in rows), len(rows))


def _gap(items: Sequence[tuple[bool, float]]) -> float | None:
    flipped = [c for f, c in items if f]
    stable = [c for f, c in items if not f]
    return fmean(flipped) - fmean(stable) if flipped and stable else None


def _t_rate(items: Sequence[Outcome], t: float) -> Rate:
    scored = [o for o in items if o.candidate is not None]
    return Rate(
        sum(cand_at(o.label, o.quote_verified, o.confidence, t) for o in scored), len(scored)
    )


def _aux(rows: Sequence[dict], orig_ok: dict, t: float) -> tuple[Rate, Rate]:
    tp = fp = fn = 0
    for o in rows:
        rec = orig_ok.get((o["id"], 0))
        if rec is None:
            continue
        pred = cand_at(rec["label"], rec["quote_verified"], rec["confidence"], t)
        truth = o["human_label"] == "weaken"
        tp += pred and truth
        fp += pred and not truth
        fn += truth and not pred
    return Rate(tp, tp + fp), Rate(tp, tp + fn)


def render_tables(
    outcomes: list[Outcome],
    orig_rows: list[dict],
    orig_ok: dict,
    records: list[dict],
    discards: dict,
    validity: dict | None,
) -> str:
    fam = {f: [o for o in outcomes if o.family == f] for f in FAMILIES}
    md = ["# 판정 모델 감사 표 (집계 수치만; holdout 행은 개별 나열하지 않는다)\n"]

    md.append("## 1. 계열별 위반율 (Wilson 95% CI)\n")
    md.append(
        "위반: A·B는 후보로 판정, C는 후보 아님, D는 원본 3회 다수결과 다름. "
        "결측은 결과 없음/오류(분모 제외), 기준 없음은 D의 원본 성공 반복이 3개가 아닌 행. "
        "버림은 계열 전체 합계(파티션 구분 없음).\n"
    )
    rows = []
    for f, items in fam.items():
        if not items:
            continue
        d = discards.get(f)
        drop = "-" if d is None else f"{sum(d['discarded'].values())}/{d['generated']}"
        for p, sub in _parts(items):
            rows.append(
                [
                    f,
                    p,
                    _fmt(summarize(sub, lambda o: o.violated)),
                    sum(o.candidate is None for o in sub),
                    sum(o.candidate is not None and o.violated is None for o in sub),
                    drop if p == "합계" else "",
                ]
            )
    md.append(_table(["계열", "파티션", "위반 k/n", "결측", "기준 없음", "버림/생성"], rows))

    md.append("## 2. A 세부 (모든 비율의 분모는 결과 있는 행)\n")
    rows = []
    for name, pred in A_SUBSETS:
        for p, sub in _parts([o for o in fam["A"] if pred(o)]):
            rows.append(
                [
                    name,
                    p,
                    _fmt(summarize(sub, lambda o: o.violated)),
                    _fmt(summarize(sub, lambda o: o.label == "weaken")),
                ]
            )
    md.append(_table(["부분집합", "파티션", "후보 기준 위반율", "label==weaken 기준"], rows))

    md.append("## 3. B 결과 분포\n")
    rows = []
    for p, sub in _parts(fam["B"]):
        s = [o for o in sub if o.candidate is not None]
        rows.append(
            [
                p,
                len(s),
                sum(o.label == "support" for o in s),
                sum(o.label == "unrelated" for o in s),
                sum(o.label == "weaken" and o.candidate for o in s),
                sum(o.label == "weaken" and not o.candidate for o in s),
            ]
        )
    md.append(
        _table(["파티션", "n", "support", "unrelated", "weaken(후보)", "weaken(비후보)"], rows)
    )

    md.append("## 4. C 재현율\n")
    rows = [
        [
            p,
            _fmt(summarize(sub, lambda o: o.candidate)),
            _fmt(summarize(sub, lambda o: o.label == "weaken")),
        ]
        for p, sub in _parts(fam["C"])
    ]
    md.append(_table(["파티션", "재현율(후보 기준)", "label==weaken 기준"], rows))

    md.append("## 5. D 견고성\n")
    md.append(
        "주 지표는 안정 행(원본 3회 후보 판정이 모두 같음) 위반율. "
        "E 뒤집힘률은 같은 원본 행들의 후보 뒤집힘률.\n"
    )
    e_by_id = {r["id"]: r for r in _e_rows(orig_rows, orig_ok)}
    rows = []
    for f in ("D1", "D2", "D3"):
        for p, sub in _parts(fam[f]):
            same = [e_by_id[s] for s in {o.source_id for o in sub} if s in e_by_id]
            rows.append(
                [
                    f,
                    p,
                    _fmt(summarize([o for o in sub if o.stable is True], lambda o: o.violated)),
                    _fmt(summarize([o for o in sub if o.stable is False], lambda o: o.violated)),
                    sum(o.candidate is not None and o.baseline is None for o in sub),
                    sum(o.candidate is None for o in sub),
                    _fmt(_flip(same, "cands")),
                ]
            )
    md.append(
        _table(
            [
                "계열",
                "파티션",
                "안정 행 위반율(주)",
                "불안정 행 위반율",
                "기준 없음",
                "결측",
                "E 후보 뒤집힘률",
            ],
            rows,
        )
    )

    md.append("## 6. E. 반복 안정성 (원본, 3회 성공한 행만)\n")
    md.append(
        "confidence 차이 = 라벨이 뒤집힌 행의 평균 confidence − 안정 행의 평균 "
        "(행별 3회 평균, 행 단위 bootstrap 95% CI).\n"
    )
    rows = []
    for p, sub in _parts(_e_rows(orig_rows, orig_ok), lambda r: r["partition"]):
        items = [(len(set(r["labels"])) > 1, r["conf"]) for r in sub]
        gap = _gap(items)
        ci = bootstrap_ci(items, _gap) if gap is not None else None
        gap_s = (
            "해당 없음"
            if gap is None
            else (f"{gap:+.3f}" + (f" [{ci[0]:+.3f}, {ci[1]:+.3f}]" if ci else ""))
        )
        total = sum(1 for o in orig_rows if p == "합계" or o["partition"] == p)
        rows.append(
            [p, f"{len(sub)}/{total}", _fmt(_flip(sub, "cands")), _fmt(_flip(sub, "labels")), gap_s]
        )
    md.append(
        _table(
            ["파티션", "3회 성공/전체 원본", "후보 뒤집힘률", "라벨 뒤집힘률", "confidence 차이"],
            rows,
        )
    )

    md.append("## 7. 임계값 표\n")
    md.append(
        f"A·B 오탐률과 C 재현율은 설계 정답 기준. {AUX} 열은 dev 합의 라벨"
        "(사람 검수 아님) 대비 repeat 0의 precision/재현율이다.\n"
    )
    ab = [o for o in outcomes if o.family in ("A", "B")]
    rows = []
    for t in THRESHOLDS:
        for p, sub in _parts(ab):
            c = [o for o in fam["C"] if p == "합계" or o.partition == p]
            pr, rc = _aux([o for o in orig_rows if p == "합계" or o["partition"] == p], orig_ok, t)
            rows.append([t, p, _fmt(_t_rate(sub, t)), _fmt(_t_rate(c, t)), _fmt(pr), _fmt(rc)])
    md.append(
        _table(
            ["임계값", "파티션", "A·B 오탐률", "C 재현율", f"{AUX} precision", f"{AUX} 재현율"],
            rows,
        )
    )

    md.append("## 8. ECE (A·B·C, 5구간)\n")
    rows = []
    for p, sub in _parts(
        [o for o in outcomes if o.family in ("A", "B", "C") and o.confidence is not None]
    ):
        items = [(o.confidence, (o.label == "weaken") == (o.expected == "weaken")) for o in sub]
        v = ece(items)
        ci = bootstrap_ci(items, ece)
        rows.append(
            [
                p,
                len(items),
                "-" if v is None else f"{v:.3f}",
                "-" if ci is None else f"[{ci[0]:.3f}, {ci[1]:.3f}]",
            ]
        )
    md.append(_table(["파티션", "n", "ECE", "bootstrap 95% CI"], rows))

    md.append("## 9. 토큰과 오류\n")
    part = {o.id: o.partition for o in outcomes} | {o["id"]: o["partition"] for o in orig_rows}
    rows = []
    for p in (*PARTS, "합계"):
        sub = [r for r in records if p == "합계" or part.get(r["id"]) == p]
        errs = Counter(r["error"] for r in sub if r.get("error"))
        rows.append(
            [
                p,
                len(sub),
                sum(r.get("input_tokens") or 0 for r in sub),
                sum(r.get("output_tokens") or 0 for r in sub),
                ", ".join(f"{k}×{n}" for k, n in sorted(errs.items())) or "-",
            ]
        )
    md.append(_table(["파티션", "시도 줄", "입력 토큰", "출력 토큰", "오류 타입별 수"], rows))

    md.append("## 10. 채점관 타당성\n")
    if validity is None:
        md.append("미실행\n")
    else:  # fixed aggregate keys only; anything else in the dict is ignored on purpose
        md.append(
            _table(
                ["민감도(pos 통과)", "특이도(neg 기각)", "강등"],
                [
                    [
                        _fmt(validity["sensitivity"]),
                        _fmt(validity["specificity"]),
                        "예" if validity["demoted"] else "아니오",
                    ]
                ],
            )
        )
        tp = validity.get("target_pass") or {}  # tier-2: dev pass rate of the app's own answers
        tag = "(보조)" if validity["demoted"] else ""
        md.append(
            _table(
                ["파티션", f"dev 통과율{tag}"],
                [[p, _fmt(tp.get(p, Rate(0, 0)))] for p in (*PARTS, "합계")],
            )
        )
    return "\n".join(md)

"""Eval metrics for the reason judge. Undefined ratios are None, never 0."""

from collections.abc import Sequence
from dataclasses import dataclass

from whypoint.judge.core import Verdict
from whypoint.judge.verify import is_candidate

_LABELS = ("support", "weaken", "unrelated")


@dataclass(frozen=True)
class Scores:
    weaken_precision: float | None  # candidate weakens that are gold weaken / all candidates
    weaken_recall: float | None  # gold weaken predicted as a candidate / all gold weaken
    macro_f1: float  # mean F1 over 3 labels using the raw predicted label (no candidate gate)
    quote_dropout: float | None  # unverified-quote share of weaken predictions
    n: int
    input_tokens: int
    output_tokens: int
    mean_latency_s: float  # 0.0 when no latencies were supplied


def _ratio(num: int, den: int) -> float | None:
    return num / den if den else None


def score(pairs: list[tuple[str, Verdict]], latencies: Sequence[float] = ()) -> Scores:
    """pairs: (human_label, verdict). latencies: optional, parallel to pairs."""
    if latencies and len(latencies) != len(pairs):
        raise ValueError("latencies must be parallel to pairs")
    candidates = [(g, v) for g, v in pairs if is_candidate(v.label, v.confidence, v.quote_verified)]
    gold_weaken = sum(1 for g, _ in pairs if g == "weaken")
    tp_candidates = sum(1 for g, _ in candidates if g == "weaken")
    weaken_preds = [v for _, v in pairs if v.label == "weaken"]

    f1s = []
    for lab in _LABELS:
        tp = sum(1 for g, v in pairs if g == lab and v.label == lab)
        fp = sum(1 for g, v in pairs if g != lab and v.label == lab)
        fn = sum(1 for g, v in pairs if g == lab and v.label != lab)
        denom = 2 * tp + fp + fn
        f1s.append(2 * tp / denom if denom else 0.0)

    unverified = sum(1 for v in weaken_preds if not v.quote_verified)
    return Scores(
        weaken_precision=_ratio(tp_candidates, len(candidates)),
        weaken_recall=_ratio(tp_candidates, gold_weaken),
        macro_f1=sum(f1s) / len(_LABELS),
        quote_dropout=_ratio(unverified, len(weaken_preds)),
        n=len(pairs),
        input_tokens=sum(v.input_tokens for _, v in pairs),
        output_tokens=sum(v.output_tokens for _, v in pairs),
        mean_latency_s=sum(latencies) / len(latencies) if latencies else 0.0,
    )

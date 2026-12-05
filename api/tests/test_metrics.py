import pytest

from whypoint.judge.core import Verdict
from whypoint.judge.metrics import score


def V(label, conf=0.9, verified=True, tin=10, tout=5):
    return Verdict(label, "q", conf, "r", verified, "{}", tin, tout)


def test_score_hand_computed():
    # (gold, predicted verdict); candidate = weaken AND verified AND conf >= 0.7
    pairs = [
        ("weaken", V("weaken", 0.9)),  # 1 candidate, TP
        ("weaken", V("weaken", 0.8)),  # 2 candidate, TP
        ("weaken", V("support")),  # 3 missed
        ("support", V("weaken", 0.9)),  # 4 candidate, false positive
        ("support", V("support")),  # 5
        ("unrelated", V("unrelated")),  # 6
        ("unrelated", V("weaken", 0.9, verified=False)),  # 7 weaken pred, not candidate
        ("weaken", V("weaken", 0.5)),  # 8 weaken pred, below threshold, not candidate
    ]
    s = score(pairs)
    assert s.n == 8
    # precision: candidates = rows 1,2,4 -> 3; true weaken among them = 1,2 -> 2/3
    assert s.weaken_precision == pytest.approx(2 / 3)
    # recall: gold weaken = rows 1,2,3,8 -> 4; predicted candidate among them = 1,2 -> 2/4
    assert s.weaken_recall == pytest.approx(0.5)
    # quote_dropout: weaken predictions = rows 1,2,4,7,8 -> 5; unverified = row 7 -> 1/5
    assert s.quote_dropout == pytest.approx(0.2)
    # macro F1 by predicted label, F1 = 2TP / (2TP + FP + FN)
    # weaken: gold {1,2,3,8}, pred {1,2,4,7,8}; TP=3 FP=2 FN=1 -> 6/9 = 2/3
    # support: gold {4,5}, pred {3,5}; TP=1 FP=1 FN=1 -> 2/4 = 1/2
    # unrelated: gold {6,7}, pred {6}; TP=1 FP=0 FN=1 -> 2/3
    # macro = (2/3 + 1/2 + 2/3) / 3 = (11/6) / 3 = 11/18
    assert s.macro_f1 == pytest.approx(11 / 18)


def test_no_candidates_precision_none():
    s = score([("weaken", V("support")), ("support", V("support"))])
    assert s.weaken_precision is None
    assert s.weaken_recall == 0.0
    assert s.quote_dropout is None


def test_no_gold_weaken_recall_none():
    s = score([("support", V("support"))])
    assert s.weaken_recall is None


def test_unverified_weaken_counts_for_dropout_and_not_candidate():
    s = score([("weaken", V("weaken", 0.95, verified=False))])
    assert s.quote_dropout == 1.0
    assert s.weaken_precision is None
    assert s.weaken_recall == 0.0


def test_confidence_069_not_candidate():
    s = score([("weaken", V("weaken", 0.69))])
    assert s.weaken_precision is None
    assert s.weaken_recall == 0.0
    assert s.quote_dropout == 0.0


def test_tokens_and_latency_aggregate():
    pairs = [("support", V("support", tin=100, tout=7)), ("weaken", V("weaken", tin=50, tout=3))]
    s = score(pairs, latencies=[1.0, 2.0])
    assert s.input_tokens == 150 and s.output_tokens == 10
    assert s.mean_latency_s == pytest.approx(1.5)
    assert score(pairs).mean_latency_s == 0.0


def test_latency_length_mismatch_rejected():
    with pytest.raises(ValueError):
        score([("support", V("support"))], latencies=[1.0, 2.0])


def test_empty_pairs():
    s = score([])
    assert s.n == 0 and s.macro_f1 == 0.0 and s.weaken_precision is None

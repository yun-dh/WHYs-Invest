import itertools

import pytest

from whypoint.audit.stats import THRESHOLDS, Rate, bootstrap_ci, cand_at, ece, majority, wilson
from whypoint.judge.verify import is_candidate


def test_wilson_anchor():
    lo, hi = wilson(8, 8)
    assert lo == pytest.approx(0.6756, abs=1e-3)
    assert hi == 1.0
    assert wilson(0, 0) is None
    assert wilson(0, 10)[0] == 0.0
    lo, hi = wilson(5, 10)  # symmetric around 0.5
    assert lo == pytest.approx(1 - hi)
    assert lo == pytest.approx(0.2366, abs=1e-3)


def test_rate():
    r = Rate(8, 8)
    assert r.value == 1.0 and r.ci == wilson(8, 8)
    assert Rate(0, 0).value is None and Rate(0, 0).ci is None


def test_majority():
    assert majority([True, True, False]) is True
    assert majority([False]) is False
    for bad in ([], [True, False]):
        with pytest.raises(ValueError):
            majority(bad)


def test_cand_at_matches_rule():
    assert 0.7 in THRESHOLDS
    confs = [0.0, 0.5, 0.69, 0.7, 0.71, 1.0]
    labels = ["weaken", "not_weaken", "unclear"]
    for label, verified, conf in itertools.product(labels, [True, False], confs):
        assert cand_at(label, verified, conf, 0.7) == is_candidate(label, conf, verified)
    assert cand_at("weaken", True, 0.6, 0.6) and not cand_at("weaken", True, 0.6, 0.65)


def test_ece_extremes():
    assert ece([(1.0, True)] * 4) == 0.0
    assert ece([(1.0, False)] * 4) == 1.0
    assert ece([]) is None


def test_ece_bins_and_validation():
    # bins of width 0.2: 0.1 -> bin 0 (acc 0), 0.9 and 1.0 -> last bin (mean 0.95, acc 1)
    got = ece([(0.1, False), (0.9, True), (1.0, True)])
    assert got == pytest.approx((1 / 3) * 0.1 + (2 / 3) * 0.05)
    for bad in (-0.1, 1.1):
        with pytest.raises(ValueError):
            ece([(bad, True)])


def test_bootstrap_deterministic():
    data = [1.0, 0.0, 1.0, 1.0, 0.0, 1.0, 0.0, 1.0]

    def mean(xs):
        return sum(xs) / len(xs)

    a = bootstrap_ci(data, mean, n_boot=500)
    assert a == bootstrap_ci(data, mean, n_boot=500)
    assert a[0] <= mean(data) <= a[1]
    assert bootstrap_ci([0.5] * 6, mean) == (0.5, 0.5)
    assert bootstrap_ci([], mean) is None
    assert bootstrap_ci(data, lambda xs: None) is None

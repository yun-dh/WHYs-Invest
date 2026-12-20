"""Pure statistics helpers for the judge audit (standard library only)."""

import math
import random
from collections.abc import Callable, Sequence
from dataclasses import dataclass

THRESHOLDS = (0.5, 0.55, 0.6, 0.65, 0.7, 0.75, 0.8, 0.85, 0.9)


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float] | None:
    """Wilson score interval for k/n, clamped to [0, 1]. None when n == 0 (like metrics._ratio)."""
    if n == 0:
        return None
    p = k / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, center - half), min(1.0, center + half)


@dataclass(frozen=True)
class Rate:
    k: int
    n: int

    @property
    def value(self) -> float | None:
        return self.k / self.n if self.n else None

    @property
    def ci(self) -> tuple[float, float] | None:
        return wilson(self.k, self.n)


def majority(xs: Sequence[bool]) -> bool:
    if len(xs) % 2 == 0:  # also rejects empty
        raise ValueError("majority needs an odd number of votes")
    return sum(xs) * 2 > len(xs)


def cand_at(label: str, verified: bool, conf: float, t: float) -> bool:
    """verify.is_candidate with the confidence threshold as a parameter."""
    return label == "weaken" and verified and conf >= t


def ece(items: Sequence[tuple[float, bool]], n_bins: int = 5) -> float | None:
    """Expected calibration error over equal-width bins of [0, 1]; conf 1.0 falls in the last bin.

    ECE = sum over non-empty bins of (n_bin / N) * |mean_conf - accuracy|.
    items: (confidence, correct) pairs.
    """
    if not items:
        return None
    bins: list[list[tuple[float, bool]]] = [[] for _ in range(n_bins)]
    for conf, ok in items:
        if not 0.0 <= conf <= 1.0:
            raise ValueError("confidence must be within [0, 1]")
        bins[min(int(conf * n_bins), n_bins - 1)].append((conf, ok))
    total = len(items)
    return sum(
        len(b) / total * abs(sum(c for c, _ in b) / len(b) - sum(ok for _, ok in b) / len(b))
        for b in bins
        if b
    )


def _quantile(sorted_xs: Sequence[float], q: float) -> float:
    pos = q * (len(sorted_xs) - 1)  # linear interpolation between order statistics
    lo = math.floor(pos)
    hi = min(lo + 1, len(sorted_xs) - 1)
    return sorted_xs[lo] + (sorted_xs[hi] - sorted_xs[lo]) * (pos - lo)


def bootstrap_ci[T](
    items: Sequence[T],
    stat: Callable[[Sequence[T]], float | None],
    n_boot: int = 2000,
    seed: int = 20261219,
    alpha: float = 0.05,
) -> tuple[float, float] | None:
    """Percentile bootstrap interval: resample items with replacement n_boot times, drop None stats,
    take the alpha/2 and 1 - alpha/2 quantiles. None if items is empty or every stat is None."""
    if not items:
        return None
    rng = random.Random(seed)
    n = len(items)
    stats = [s for s in (stat(rng.choices(items, k=n)) for _ in range(n_boot)) if s is not None]
    if not stats:
        return None
    stats.sort()
    return _quantile(stats, alpha / 2), _quantile(stats, 1 - alpha / 2)

"""Fixed vocabularies shared by services and request schemas (mirrored in web/lib/constants.ts)."""

REASON_TYPES = (
    "earnings",
    "contract",
    "theme",
    "dividend",
    "chart",
    "recommendation",
    "other",
)
SELL_REASONS = ("target_hit", "reason_weak", "stop", "need_cash", "other")
CHART_PRESETS = ("below_ma20", "below_ma60", "drop_pct")

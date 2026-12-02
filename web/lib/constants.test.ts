import { describe, expect, it } from "vitest";
import { CHART_PRESETS, REASON_TYPES, SELL_REASONS, labelOf } from "./constants";

describe("constants", () => {
  it("match the backend vocabularies", () => {
    expect(REASON_TYPES.map((r) => r.value)).toEqual([
      "earnings", "contract", "theme", "dividend", "chart", "recommendation", "other",
    ]);
    expect(SELL_REASONS.map((r) => r.value)).toEqual([
      "target_hit", "reason_weak", "stop", "need_cash", "other",
    ]);
    expect(CHART_PRESETS.map((r) => r.value)).toEqual(["below_ma20", "below_ma60", "drop_pct"]);
  });

  it("labelOf falls back to the raw value for unknown entries", () => {
    expect(labelOf(REASON_TYPES, "theme")).toBe("테마");
    expect(labelOf(REASON_TYPES, "none")).toBe("none");
  });
});

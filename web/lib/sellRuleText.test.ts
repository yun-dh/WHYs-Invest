import { describe, expect, it } from "vitest";
import { describeSellRule } from "./sellRuleText";

const base = {
  target_price: null,
  stop_price: null,
  chart_preset: null,
  chart_param: null,
  notify_on_weaken: true,
};

describe("describeSellRule", () => {
  it("says so when there is no rule", () => {
    expect(describeSellRule(null)).toEqual(["설정한 팔 조건이 없어요"]);
  });

  it("lists every condition that is set", () => {
    expect(
      describeSellRule({
        ...base,
        target_price: 1500,
        stop_price: 800,
        chart_preset: "drop_pct",
        chart_param: 10,
      }),
    ).toEqual([
      "산 이유가 약해지면 알림",
      "목표가 1,500원",
      "손절가 800원",
      "매수가 대비 하락률(%) 10%",
    ]);
  });

  it("describes preset chart conditions by label", () => {
    expect(describeSellRule({ ...base, chart_preset: "below_ma20" })).toContain("종가가 20일선 아래");
  });

  it("mentions a switched-off weaken alert", () => {
    expect(describeSellRule({ ...base, notify_on_weaken: false })).toEqual([
      "산 이유가 약해져도 알리지 않음",
    ]);
  });
});

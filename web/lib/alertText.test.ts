import { describe, expect, it } from "vitest";
import { alertMessage, isDartUrl, weakenResponseText } from "./alertText";
import type { AlertItem } from "./types";

const base: AlertItem = {
  id: "a",
  position_id: "p",
  stock_code: "005930",
  stock_name: "삼성전자",
  kind: "price_stop",
  basis: "close",
  trade_date: "2026-12-03",
  threshold: 96000,
  observed: 95000,
  close: 95000,
  preset: null,
  title: null,
  url: null,
  label: null,
  reason_types: ["earnings"],
  reason_memo: null,
  created_at: "2026-12-04T00:00:00Z",
  read_at: null,
  quote: null,
  user_action: null,
  position_open: true,
};

const disclosure: AlertItem = {
  ...base,
  kind: "disclosure",
  basis: "20261203000123",
  threshold: null,
  observed: null,
  close: null,
  title: "유상증자결정",
  url: "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=20261203000123",
  label: "자금 조달",
};

describe("alertMessage", () => {
  it("states a stop hit on the close", () => {
    expect(alertMessage(base)).toBe("손절가 96,000원 · 2026년 12월 3일 종가 95,000원 (손절가 이하)");
  });
  it("states an intraday touch with the close", () => {
    expect(alertMessage({ ...base, basis: "touch", observed: 94000, close: 98000 })).toBe(
      "손절가 96,000원 · 2026년 12월 3일 장중 저가 94,000원 (종가 98,000원)",
    );
  });
  it("states a target hit on the close", () => {
    expect(
      alertMessage({ ...base, kind: "price_target", threshold: 110000, observed: 111000, close: 111000 }),
    ).toBe("목표가 110,000원 · 2026년 12월 3일 종가 111,000원 (목표가 이상)");
  });
  it("states a target touch", () => {
    expect(
      alertMessage({
        ...base,
        kind: "price_target",
        basis: "touch",
        threshold: 110000,
        observed: 112000,
        close: 105000,
      }),
    ).toBe("목표가 110,000원 · 2026년 12월 3일 장중 고가 112,000원 (종가 105,000원)");
  });
  it("states a moving-average cross", () => {
    expect(alertMessage({ ...base, kind: "chart", preset: "below_ma20", threshold: 99500, close: 90000 })).toBe(
      "2026년 12월 3일 종가 90,000원 · 20일 이동평균 99,500원 아래",
    );
    expect(alertMessage({ ...base, kind: "chart", preset: "below_ma60", threshold: 99500, close: 90000 })).toContain(
      "60일 이동평균",
    );
  });
  it("states a drop below the percent level", () => {
    expect(alertMessage({ ...base, kind: "chart", preset: "drop_pct", threshold: 90000, close: 89000 })).toBe(
      "2026년 12월 3일 종가 89,000원 · 평균 매수가 대비 하락 기준 90,000원 이하",
    );
  });
  it("never tells the user to sell", () => {
    const variants: AlertItem[] = [
      base,
      { ...base, basis: "touch" },
      { ...base, kind: "price_target" },
      { ...base, kind: "price_target", basis: "touch" },
      { ...base, kind: "chart", preset: "below_ma20" },
      { ...base, kind: "chart", preset: "drop_pct" },
      disclosure,
      { ...disclosure, title: null },
      { ...base, threshold: null },
    ];
    for (const a of variants) {
      expect(alertMessage(a)).not.toMatch(/팔|매도하|손절하/);
    }
  });
  it("states a disclosure with its title", () => {
    expect(alertMessage(disclosure)).toBe("2026년 12월 3일 공시: 유상증자결정");
  });
  it("falls back when the disclosure has no title", () => {
    expect(alertMessage({ ...disclosure, title: null })).toBe("2026년 12월 3일 중요 공시");
  });
  it("falls back to a neutral line when a price alert lacks its numbers", () => {
    expect(alertMessage({ ...base, threshold: null })).toBe("2026년 12월 3일 알림");
    expect(alertMessage({ ...base, kind: "price_target", observed: null })).toBe("2026년 12월 3일 알림");
    expect(alertMessage({ ...base, basis: "touch", close: null })).toBe("2026년 12월 3일 알림");
    expect(alertMessage({ ...base, kind: "chart", preset: "below_ma20", close: null })).toBe(
      "2026년 12월 3일 알림",
    );
    expect(alertMessage({ ...base, kind: "chart", preset: "drop_pct", threshold: null })).toBe(
      "2026년 12월 3일 알림",
    );
  });
});

describe("reason_weaken", () => {
  it("is worded like a disclosure", () => {
    expect(alertMessage({ ...disclosure, kind: "reason_weaken" })).toBe("2026년 12월 3일 공시: 유상증자결정");
  });
  it("words the user's response", () => {
    expect(weakenResponseText("keep")).toBe("유지함");
    expect(weakenResponseText("edit_reason")).toBe("이유를 고침");
    expect(weakenResponseText("edit_rule")).toBe("팔 조건을 고침");
    expect(weakenResponseText(null)).toBeNull();
  });
});

describe("isDartUrl", () => {
  it("accepts only DART https links", () => {
    expect(isDartUrl("https://dart.fss.or.kr/dsaf001/main.do?rcpNo=1")).toBe(true);
    expect(isDartUrl("http://dart.fss.or.kr/x")).toBe(false);
    expect(isDartUrl("https://dart.fss.or.kr.evil.com/x")).toBe(false);
    expect(isDartUrl("javascript:alert(1)")).toBe(false);
    expect(isDartUrl(null)).toBe(false);
  });
});

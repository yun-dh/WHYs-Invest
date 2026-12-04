import { describe, expect, it } from "vitest";
import {
  buildSellRule,
  emptyBuyForm,
  fieldsFromRule,
  toBuyPayload,
  validateBuyForm,
  type BuyFormState,
} from "./buyForm";

const TODAY = "2026-12-02";

function form(overrides: Partial<BuyFormState> = {}): BuyFormState {
  return {
    ...emptyBuyForm(TODAY),
    stock: { code: "005930", name: "삼성전자" },
    price: "1000",
    qty: "10",
    ...overrides,
  };
}

describe("validateBuyForm", () => {
  it("accepts a minimal purchase with no reason (skipping is allowed)", () => {
    expect(validateBuyForm(form(), TODAY)).toEqual({});
  });

  it("flags a picked disclosure with no reason type", () => {
    const errors = validateBuyForm(form({ sourceTitle: "공시 제목" }), TODAY);
    expect(errors.reasonTypes).toBe("이유 유형을 하나 이상 선택하세요");
  });

  it("ignores a picked disclosure when later is checked", () => {
    expect(validateBuyForm(form({ later: true, sourceTitle: "공시 제목" }), TODAY).reasonTypes).toBeUndefined();
  });

  it("accepts a picked disclosure together with a reason type", () => {
    const errors = validateBuyForm(form({ reasonTypes: ["disclosure"], sourceTitle: "공시 제목" }), TODAY);
    expect(errors.reasonTypes).toBeUndefined();
  });

  it("requires a stock", () => {
    expect(validateBuyForm(form({ stock: null }), TODAY).stock).toBeDefined();
  });

  it.each(["", "0", "-5", "abc", "1.5"])("rejects price %j", (price) => {
    expect(validateBuyForm(form({ price }), TODAY).price).toBeDefined();
  });

  it.each(["", "0", "-1", "x"])("rejects quantity %j", (qty) => {
    expect(validateBuyForm(form({ qty }), TODAY).qty).toBeDefined();
  });

  it("requires a date and rejects future dates", () => {
    expect(validateBuyForm(form({ tradedAt: "" }), TODAY).tradedAt).toBeDefined();
    expect(validateBuyForm(form({ tradedAt: "2026-12-03" }), TODAY).tradedAt).toBeDefined();
    expect(validateBuyForm(form({ tradedAt: TODAY }), TODAY).tradedAt).toBeUndefined();
  });

  it("asks for a reason type when only a memo was written", () => {
    const errors = validateBuyForm(form({ memo: "실적이 좋아서" }), TODAY);
    expect(errors.reasonTypes).toBe("이유 유형을 하나 이상 선택하세요");
  });

  it("does not validate reason or sell rule when 'later' is checked", () => {
    const errors = validateBuyForm(
      form({ later: true, memo: "메모만", targetPrice: "abc", chartPreset: "drop_pct" }),
      TODAY,
    );
    expect(errors).toEqual({});
  });

  it("requires a percentage for the drop_pct preset", () => {
    expect(
      validateBuyForm(form({ chartPreset: "drop_pct" }), TODAY).chartParam,
    ).toBeDefined();
    expect(
      validateBuyForm(form({ chartPreset: "drop_pct", chartParam: "10" }), TODAY).chartParam,
    ).toBeUndefined();
  });

  it("rejects non-positive target and stop prices when filled in", () => {
    const errors = validateBuyForm(form({ targetPrice: "0", stopPrice: "abc" }), TODAY);
    expect(errors.targetPrice).toBeDefined();
    expect(errors.stopPrice).toBeDefined();
  });
});

describe("toBuyPayload", () => {
  it("strips thousands separators and sends integers", () => {
    const payload = toBuyPayload(form({ price: "12,300", qty: "1,000" }));
    expect(payload.price).toBe(12300);
    expect(payload.qty).toBe(1000);
    expect(payload.stock_code).toBe("005930");
    expect(payload.traded_at).toBe(TODAY);
  });

  it("sends null reason and null rule for an untouched form", () => {
    const payload = toBuyPayload(form());
    expect(payload.reason).toBeNull();
    expect(payload.sell_rule).toBeNull();
  });

  it("sends the reason with a trimmed memo", () => {
    const payload = toBuyPayload(form({ reasonTypes: ["earnings", "theme"], memo: "  실적  " }));
    expect(payload.reason).toEqual({
      types: ["earnings", "theme"],
      memo: "실적",
      source_title: null,
    });
  });

  it("sends the chosen disclosure title as source_title", () => {
    const payload = toBuyPayload(
      form({ reasonTypes: ["disclosure"], sourceTitle: "단일판매ㆍ공급계약체결" }),
    );
    expect(payload.reason?.source_title).toBe("단일판매ㆍ공급계약체결");
  });

  it("sends a null source_title when none is chosen", () => {
    const payload = toBuyPayload(form({ reasonTypes: ["theme"], sourceTitle: "" }));
    expect(payload.reason?.source_title).toBeNull();
  });

  it("sends no reason at all when later is checked, even with a source title", () => {
    const payload = toBuyPayload(
      form({ later: true, reasonTypes: ["theme"], sourceTitle: "공시 제목" }),
    );
    expect(payload.reason).toBeNull();
  });

  it("sends a null memo when it is blank", () => {
    const payload = toBuyPayload(form({ reasonTypes: ["theme"], memo: "   " }));
    expect(payload.reason?.memo).toBeNull();
  });

  it("builds a sell rule from the filled fields", () => {
    const payload = toBuyPayload(form({ targetPrice: "1,500", stopPrice: "800" }));
    expect(payload.sell_rule).toEqual({
      target_price: 1500,
      stop_price: 800,
      chart_preset: null,
      chart_param: null,
      notify_on_weaken: true,
    });
  });

  it("keeps a rule when the user turned the weaken alert off, even if nothing else is set", () => {
    const payload = toBuyPayload(form({ notifyOnWeaken: false }));
    expect(payload.sell_rule).toEqual({
      target_price: null,
      stop_price: null,
      chart_preset: null,
      chart_param: null,
      notify_on_weaken: false,
    });
  });

  it("sends chart_param only for the drop_pct preset", () => {
    const drop = toBuyPayload(form({ chartPreset: "drop_pct", chartParam: "10" }));
    expect(drop.sell_rule?.chart_param).toBe(10);
    const ma = toBuyPayload(form({ chartPreset: "below_ma20", chartParam: "10" }));
    expect(ma.sell_rule?.chart_preset).toBe("below_ma20");
    expect(ma.sell_rule?.chart_param).toBeNull();
  });

  it("drops reason and rule when 'later' is checked", () => {
    const payload = toBuyPayload(
      form({ later: true, reasonTypes: ["theme"], targetPrice: "2000", notifyOnWeaken: false }),
    );
    expect(payload.reason).toBeNull();
    expect(payload.sell_rule).toBeNull();
  });
});

describe("sell rule helpers for editing", () => {
  it("fieldsFromRule fills the form strings from a saved rule", () => {
    expect(
      fieldsFromRule({
        target_price: 1500,
        stop_price: null,
        chart_preset: "drop_pct",
        chart_param: 10,
        notify_on_weaken: false,
      }),
    ).toEqual({
      targetPrice: "1500",
      stopPrice: "",
      chartPreset: "drop_pct",
      chartParam: "10",
      notifyOnWeaken: false,
    });
  });

  it("fieldsFromRule(null) gives the defaults", () => {
    expect(fieldsFromRule(null)).toEqual({
      targetPrice: "",
      stopPrice: "",
      chartPreset: "",
      chartParam: "",
      notifyOnWeaken: true,
    });
  });

  it("buildSellRule always returns a rule, even when nothing is set", () => {
    expect(buildSellRule(fieldsFromRule(null))).toEqual({
      target_price: null,
      stop_price: null,
      chart_preset: null,
      chart_param: null,
      notify_on_weaken: true,
    });
  });

  it("round-trips a saved rule", () => {
    const rule = {
      target_price: 1500,
      stop_price: 800,
      chart_preset: "drop_pct",
      chart_param: 10,
      notify_on_weaken: false,
    };
    expect(buildSellRule(fieldsFromRule(rule))).toEqual(rule);
  });
});

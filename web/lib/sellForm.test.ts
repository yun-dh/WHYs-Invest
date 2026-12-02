import { describe, expect, it } from "vitest";
import { emptySellForm, toSellPayload, validateSellForm, type SellFormState } from "./sellForm";

const ctx = { heldQty: 10, firstBuyDate: "2026-01-01", today: "2026-12-02" };

function form(overrides: Partial<SellFormState> = {}): SellFormState {
  return { ...emptySellForm(ctx.today, ctx.heldQty), price: "1100", sellReason: "other", ...overrides };
}

describe("emptySellForm", () => {
  it("defaults to today and the whole holding", () => {
    expect(emptySellForm("2026-12-02", 10)).toMatchObject({
      tradedAt: "2026-12-02",
      qty: "10",
      sellReason: "",
    });
  });
});

describe("validateSellForm", () => {
  it("accepts a valid sale", () => {
    expect(validateSellForm(form(), ctx)).toEqual({});
  });
  it("rejects selling more than is held", () => {
    expect(validateSellForm(form({ qty: "11" }), ctx).qty).toBeDefined();
  });
  it.each(["", "0", "-1", "abc"])("rejects quantity %j", (qty) => {
    expect(validateSellForm(form({ qty }), ctx).qty).toBeDefined();
  });
  it.each(["", "0", "x"])("rejects price %j", (price) => {
    expect(validateSellForm(form({ price }), ctx).price).toBeDefined();
  });
  it("rejects a date before the first purchase or in the future", () => {
    expect(validateSellForm(form({ tradedAt: "2025-12-31" }), ctx).tradedAt).toBeDefined();
    expect(validateSellForm(form({ tradedAt: "2026-12-03" }), ctx).tradedAt).toBeDefined();
    expect(validateSellForm(form({ tradedAt: "2026-01-01" }), ctx).tradedAt).toBeUndefined();
  });
  it("requires a sell reason", () => {
    expect(validateSellForm(form({ sellReason: "" }), ctx).sellReason).toBeDefined();
  });
});

describe("toSellPayload", () => {
  it("strips separators and sends integers", () => {
    expect(toSellPayload(form({ price: "1,100", qty: "4", sellReason: "stop" }))).toEqual({
      traded_at: "2026-12-02",
      price: 1100,
      qty: 4,
      sell_reason: "stop",
    });
  });
});

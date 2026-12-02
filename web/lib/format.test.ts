import { describe, expect, it } from "vitest";
import { formatDateKR, formatKRW, formatPct, formatRate } from "./format";

describe("formatKRW", () => {
  it("adds thousands separators and the won sign", () => {
    expect(formatKRW(12300)).toBe("12,300원");
    expect(formatKRW(0)).toBe("0원");
  });
  it("shows a dash for missing values", () => {
    expect(formatKRW(null)).toBe("-");
  });
});

describe("formatPct", () => {
  it("shows one decimal and an explicit plus sign for gains", () => {
    expect(formatPct(10)).toBe("+10.0%");
  });
  it("keeps the minus sign for losses", () => {
    expect(formatPct(-2.345)).toBe("-2.3%");
  });
  it("does not sign zero", () => {
    expect(formatPct(0)).toBe("0.0%");
  });
  it("shows a dash for missing values", () => {
    expect(formatPct(null)).toBe("-");
  });
});

describe("formatDateKR", () => {
  it("formats an ISO date as Korean year-month-day without padding", () => {
    expect(formatDateKR("2026-01-05")).toBe("2026년 1월 5일");
  });
});

describe("formatRate", () => {
  it("shows a 0..1 fraction as a whole percent", () => {
    expect(formatRate(1 / 3)).toBe("33%");
    expect(formatRate(1)).toBe("100%");
  });
  it("shows a dash for missing values", () => {
    expect(formatRate(null)).toBe("-");
  });
});

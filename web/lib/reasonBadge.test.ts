import { describe, expect, it } from "vitest";
import { reasonBadge, reasonLine, toReasonPayload } from "./reasonBadge";

describe("reasonBadge", () => {
  it("says 유지 for a reason that is holding up", () => {
    expect(reasonBadge("keep", true)).toEqual({ label: "유지", tone: "ok" });
  });
  it("says 다시 볼 필요 when the reason should be revisited", () => {
    expect(reasonBadge("review", true)).toEqual({ label: "다시 볼 필요", tone: "warn" });
  });
  it("flags positions that have no reason yet", () => {
    expect(reasonBadge(null, false)).toEqual({ label: "이유 없음", tone: "muted" });
  });
  it("treats a reason with no status as 유지", () => {
    expect(reasonBadge(null, true).label).toBe("유지");
  });
});

describe("reasonLine", () => {
  it("joins type labels and the memo", () => {
    expect(reasonLine(["contract", "theme"], "단독 공급 계약")).toBe(
      "계약·사업 소식 · 테마 — 단독 공급 계약",
    );
  });
  it("omits the memo when there is none", () => {
    expect(reasonLine(["dividend"], null)).toBe("배당");
  });
  it("is empty without types", () => {
    expect(reasonLine([], null)).toBe("");
  });
});

describe("toReasonPayload", () => {
  it("keeps the existing source_title when the reason is edited", () => {
    const edit = { types: ["news"], memo: "  새 메모  " };
    expect(toReasonPayload(edit, "유상증자결정")).toEqual({
      types: ["news"],
      memo: "새 메모",
      source_title: "유상증자결정",
    });
  });
  it("sends null memo and source when there are none", () => {
    expect(toReasonPayload({ types: ["news"], memo: " " }, null)).toEqual({
      types: ["news"],
      memo: null,
      source_title: null,
    });
  });
});

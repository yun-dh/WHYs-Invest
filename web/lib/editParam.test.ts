import { describe, expect, it } from "vitest";
import { parseEditParam } from "./editParam";

describe("parseEditParam", () => {
  it("accepts reason and sell-rule", () => {
    expect(parseEditParam("reason")).toBe("reason");
    expect(parseEditParam("sell-rule")).toBe("sell-rule");
  });
  it("ignores null and anything else", () => {
    expect(parseEditParam(null)).toBeNull();
    expect(parseEditParam("x")).toBeNull();
  });
});

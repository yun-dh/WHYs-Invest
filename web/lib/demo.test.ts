import { describe, expect, it } from "vitest";
import { isDemoUser, shouldReseed } from "./demo";

describe("isDemoUser", () => {
  it("is true only for anonymous users", () => {
    expect(isDemoUser({ is_anonymous: true })).toBe(true);
    expect(isDemoUser({ is_anonymous: false })).toBe(false);
    expect(isDemoUser({})).toBe(false);
    expect(isDemoUser(null)).toBe(false);
    expect(isDemoUser(undefined)).toBe(false);
  });
});

describe("shouldReseed", () => {
  it("reseeds once for an empty demo list", () => {
    expect(shouldReseed(true, 0, false)).toBe(true);
    expect(shouldReseed(true, 0, true)).toBe(false);
    expect(shouldReseed(false, 0, false)).toBe(false);
    expect(shouldReseed(true, 2, false)).toBe(false);
  });
});

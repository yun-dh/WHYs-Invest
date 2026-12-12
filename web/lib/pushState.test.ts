import { describe, expect, it } from "vitest";
import { pushState, urlBase64ToUint8Array } from "./pushState";

const base = { supported: true, ios: false, standalone: false, permission: "default" as const, subscribed: false };

describe("pushState", () => {
  it("iPhone not installed is ios-install even when unsupported", () => {
    expect(pushState({ ...base, ios: true, supported: false })).toBe("ios-install");
  });
  it("unsupported", () => {
    expect(pushState({ ...base, supported: false })).toBe("unsupported");
  });
  it("denied", () => {
    expect(pushState({ ...base, permission: "denied" })).toBe("denied");
  });
  it("subscribed is on", () => {
    expect(pushState({ ...base, permission: "granted", subscribed: true })).toBe("on");
  });
  it("default and not subscribed is off", () => {
    expect(pushState(base)).toBe("off");
  });
  it("installed iPhone falls through to the other rules", () => {
    expect(pushState({ ...base, ios: true, standalone: true })).toBe("off");
  });
});

describe("urlBase64ToUint8Array", () => {
  it("decodes plain base64", () => {
    expect(Array.from(urlBase64ToUint8Array("AQID"))).toEqual([1, 2, 3]);
  });
  it("decodes - and _ as + and /", () => {
    // bytes 0xfb 0xff 0xbf = "+/+/" in base64 -> "-_-_" in base64url
    expect(Array.from(urlBase64ToUint8Array("-_-_"))).toEqual([0xfb, 0xff, 0xbf]);
  });
  it("handles missing padding", () => {
    expect(Array.from(urlBase64ToUint8Array("AQ"))).toEqual([1]);
  });
});

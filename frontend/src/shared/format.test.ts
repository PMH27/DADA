import { describe, expect, it } from "vitest";

import { formatRelative, signed } from "./format";

const now = new Date("2026-11-26T12:00:00Z");

describe("formatRelative", () => {
  it("formats minutes, hours and days in Catalan", () => {
    expect(formatRelative("2026-11-26T11:59:40Z", now)).toBe("ara mateix");
    expect(formatRelative("2026-11-26T11:30:00Z", now)).toBe("fa 30 min");
    expect(formatRelative("2026-11-26T09:00:00Z", now)).toBe("fa 3 h");
    expect(formatRelative("2026-11-24T12:00:00Z", now)).toBe("fa 2 d");
  });
});

describe("signed", () => {
  it("adds an explicit plus sign only to positives", () => {
    expect([signed(2), signed(0), signed(-1)]).toEqual(["+2", "0", "-1"]);
  });
});

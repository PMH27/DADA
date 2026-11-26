import { describe, expect, it } from "vitest";

import { fmtNumber, VERDICT_STYLE } from "./VerdictCard";

describe("fmtNumber", () => {
  it("uses Catalan separators (decimal comma, thousands dot)", () => {
    expect(fmtNumber(10.9, "%")).toBe("10,9 %");
    expect(fmtNumber(49805419)).toBe("49.805.419");
    expect(fmtNumber(1100)).toBe("1.100");
    expect(fmtNumber(101.2, "% PIB")).toBe("101,2 % PIB");
  });

  it("renders a dash for missing values", () => {
    expect(fmtNumber(null)).toBe("—");
    expect(fmtNumber(undefined, "%")).toBe("—");
  });
});

describe("VERDICT_STYLE", () => {
  it("has a style for each of the five verdict labels", () => {
    expect(Object.keys(VERDICT_STYLE).sort()).toEqual(
      ["Dada imprecisa", "Enganyós", "Falta context", "No verificable", "Verdader"].sort(),
    );
  });
});

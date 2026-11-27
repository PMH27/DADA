import { describe, expect, it } from "vitest";

import { detailMessage, exportUrl, safeHttpUrl } from "./validatorApi";

describe("safeHttpUrl", () => {
  it("accepta només http(s)", () => {
    expect(safeHttpUrl("https://exemple.cat/a?b=1")).toBe("https://exemple.cat/a?b=1");
    expect(safeHttpUrl("http://exemple.cat")).toBe("http://exemple.cat/");
  });
  it("rebutja esquemes actius i valors buits", () => {
    for (const bad of ["javascript:alert(1)", "data:text/html,<b>x</b>", "file:///etc/passwd", "ftp://exemple.cat", "//exemple.cat", "no és una url", "", null, undefined]) {
      expect(safeHttpUrl(bad as string | null | undefined)).toBeNull();
    }
  });
});

describe("detailMessage", () => {
  it("usa el missatge en català del backend", () => {
    expect(detailMessage({ detail: "L'orador «x» no existeix a l'Hemeroteca." }, "fallback")).toBe("L'orador «x» no existeix a l'Hemeroteca.");
  });
  it("resumeix els errors de validació de FastAPI", () => {
    const body = { detail: [{ loc: ["body", "text"], msg: "String should have at least 20 characters" }] };
    expect(detailMessage(body, "fallback")).toBe("Dades no vàlides (text): String should have at least 20 characters");
  });
  it("cau al missatge per defecte", () => {
    expect(detailMessage(null, "fallback")).toBe("fallback");
    expect(detailMessage({ detail: 42 }, "fallback")).toBe("fallback");
  });
});

describe("exportUrl", () => {
  it("apunta a l'API local", () => {
    expect(exportUrl(7, "csv")).toBe("/api/validator/runs/7/export?format=csv");
  });
  it("en remot afegeix la clau de l'informe", () => {
    expect(exportUrl(7, "md", "abc123")).toBe("/api/validator/runs/7/export?format=md&k=abc123");
    expect(exportUrl(7, "json", null)).toBe("/api/validator/runs/7/export?format=json");
  });
});

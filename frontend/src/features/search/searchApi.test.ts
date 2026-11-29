import { describe, expect, it } from "vitest";

import { angleStyle } from "./angleStyle";
import { searchPath } from "./searchApi";

describe("searchPath", () => {
  it("construeix q, days i drop repetit, sense paràmetres buits", () => {
    expect(searchPath("habitatge", 90, [])).toBe("/api/search?q=habitatge&days=90");
    expect(searchPath("  preu del lloguer ", 30, ["alquiler", "pisos"])).toBe("/api/search?q=preu+del+lloguer&days=30&drop=alquiler&drop=pisos");
  });
});

describe("angleStyle", () => {
  it("dona l'etiqueta en català de cada angle", () => {
    expect(angleStyle("economic").label).toBe("Econòmic");
    expect(angleStyle("indeterminat").label).toBe("Sense angle clar");
    expect(angleStyle("desconegut").label).toBe("desconegut");
  });
});

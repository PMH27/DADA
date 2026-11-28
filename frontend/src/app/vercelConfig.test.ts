// Vigila la CSP de `vercel.json` (capçaleres del frontend a Vercel, ADR 0011).
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

type Header = { key: string; value: string };
const config = JSON.parse(readFileSync(resolve(import.meta.dirname, "../../vercel.json"), "utf8")) as {
  rewrites: { source: string; destination: string }[];
  headers: { source: string; headers: Header[] }[];
};
const headers = Object.fromEntries(config.headers[0].headers.map((h) => [h.key, h.value]));
const directives = Object.fromEntries(
  headers["Content-Security-Policy"].split(";").map((d) => {
    const [name, ...values] = d.trim().split(/\s+/);
    return [name, values];
  }),
);

describe("vercel.json", () => {
  it("té una CSP estricta: sense scripts ni estils en línia ni eval", () => {
    for (const name of ["default-src", "script-src", "style-src"]) expect(directives[name]).toEqual(["'self'"]);
    expect(headers["Content-Security-Policy"]).not.toMatch(/unsafe-inline|unsafe-eval|\*/);
    expect(directives["object-src"]).toEqual(["'none'"]);
    expect(directives["frame-ancestors"]).toEqual(["'none'"]);
  });

  it("només deixa connectar amb el propi origen i amb l'API https", () => {
    const [self, ...apis] = directives["connect-src"];
    expect(self).toBe("'self'");
    expect(apis).toHaveLength(1);
    expect(apis[0]).toMatch(/^https:\/\/[a-z0-9.-]+$/); // sense barra final, com VITE_API_URL
  });

  it("manté el fallback SPA i aplica les capçaleres a totes les rutes", () => {
    expect(config.rewrites).toEqual([{ source: "/(.*)", destination: "/index.html" }]);
    expect(config.headers[0].source).toBe("/(.*)");
  });
});

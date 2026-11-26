import { describe, expect, it } from "vitest";

import { buildBookmarklet, captureScript, decodeCapture } from "./bookmarklet";

const ORIGIN = "http://localhost:5180";

interface FakeDoc {
  title?: string;
  metas?: Record<string, string>;
  canonical?: string;
  ld?: string[];
  href?: string;
}

/** Executa el bookmarklet amb un document simulat i retorna els arguments de window.open. */
function run(doc: FakeDoc): { url: string; name: string } {
  const opened: { url: string; name: string }[] = [];
  const document = {
    title: doc.title ?? "",
    querySelector(sel: string) {
      const meta = sel.match(/meta\[property="([^"]+)"\]/);
      if (meta) return doc.metas?.[meta[1]] !== undefined ? { content: doc.metas[meta[1]] } : null;
      if (sel.includes('rel="canonical"')) return doc.canonical ? { href: doc.canonical } : null;
      return null;
    },
    querySelectorAll() {
      return (doc.ld ?? []).map((textContent) => ({ textContent }));
    },
  };
  const window = { open: (url: string, name: string) => opened.push({ url, name }) };
  new Function("document", "location", "window", captureScript(ORIGIN))(document, { href: doc.href ?? "https://www.publico.es/x.html" }, window);
  return opened[0];
}

describe("bookmarklet", () => {
  it("només té caràcters segurs per a una URL javascript: (sense # ni %) i usa l'origen de DADA", () => {
    const code = buildBookmarklet(ORIGIN);
    expect(code.startsWith("javascript:")).toBe(true);
    expect(code.slice("javascript:".length)).not.toMatch(/[#%]/);
    expect(code).toContain(`${ORIGIN}/captura`);
  });

  it("obre DADA amb titular, entradeta, URL canònica i data, i res més", () => {
    const { url, name } = run({
      title: "Títol del <title>",
      metas: { "og:title": "Titular OG", "og:description": "Entradeta OG", "article:published_time": "2026-11-25T21:00:00+01:00" },
      canonical: "https://www.publico.es/politica/canonic.html",
    });
    expect(name).toBe("dada_captura");
    expect(url.startsWith(`${ORIGIN}/captura#`)).toBe(true);
    expect(decodeCapture(url.slice(url.indexOf("#")))).toEqual({
      title: "Titular OG",
      summary: "Entradeta OG",
      url: "https://www.publico.es/politica/canonic.html",
      published_at: "2026-11-25T21:00:00+01:00",
    });
  });

  it("prefereix el headline i la data del JSON-LD (també dins d'@graph) i ignora JSON-LD invàlid", () => {
    const ld = [
      "{no és json",
      JSON.stringify({ "@graph": [{ "@type": "WebSite" }, { "@type": "NewsArticle", headline: "Titular LD", datePublished: "2026-11-24T10:00:00Z" }] }),
    ];
    const { url } = run({ metas: { "og:title": "Titular OG" }, ld, href: "https://www.elperiodico.com/es/a.html" });
    const got = decodeCapture(url.slice(url.indexOf("#")));
    expect(got).toMatchObject({ title: "Titular LD", published_at: "2026-11-24T10:00:00Z", url: "https://www.elperiodico.com/es/a.html" });
  });

  it("no envia mai el cos: el payload només té quatre claus", () => {
    const { url } = run({ metas: { "og:title": "T" } });
    const o = JSON.parse(decodeURIComponent(url.slice(url.indexOf("#") + 1)));
    expect(Object.keys(o).sort()).toEqual(["published_at", "summary", "title", "url"]);
  });
});

describe("decodeCapture", () => {
  const enc = (o: unknown) => "#" + encodeURIComponent(JSON.stringify(o));

  it("rebutja fragments buits, no JSON o sense http(s)", () => {
    expect(decodeCapture("")).toBeNull();
    expect(decodeCapture("#%7Bmalament")).toBeNull();
    expect(decodeCapture(enc({ title: "T", url: "javascript:alert(1)" }))).toBeNull();
    expect(decodeCapture(enc({ title: 3, url: "https://a.example/b.html" }))).toBeNull();
  });

  it("limita la mida dels camps", () => {
    const got = decodeCapture(enc({ title: "t".repeat(900), summary: "s".repeat(5000), url: "https://a.example/b.html" }));
    expect(got?.title.length).toBe(300);
    expect(got?.summary.length).toBe(1200);
  });
});

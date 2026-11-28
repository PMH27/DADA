import { expect, test } from "./fixtures";

const SCREENS: { path: string; heading: string }[] = [
  { path: "/", heading: "Titulars" },
  { path: "/mitjans", heading: "Mitjans i metodologia" },
  { path: "/temes", heading: "Temes" },
  { path: "/blindspot", heading: "Blindspot Radar" },
  { path: "/framing", heading: "Termòmetre de framing" },
  { path: "/verificador", heading: "Verificador" },
  { path: "/hemeroteca", heading: "Hemeroteca" },
  { path: "/transparencia", heading: "Transparència" },
  { path: "/ia-local", heading: "Revisió d'etiquetes · IA de context" },
  { path: "/validador", heading: "Validador de notícies i vídeos" },
  { path: "/debat-tv", heading: "Debat TV · Segona pantalla" },
];

test.describe("Totes les pantalles (mode demo)", () => {
  for (const s of SCREENS) {
    test(`carrega ${s.path} sense errors`, async ({ page, problems }) => {
      await page.goto(s.path);
      await expect(page.getByRole("heading", { level: 1, name: s.heading })).toBeVisible();
      await expect(page.getByText("Dades sintètiques de demostració")).toBeVisible(); // la UI avisa que és la demo
      expect(problems).toEqual([]);
    });
  }

  test("el menú lateral porta a cada pantalla", async ({ page }) => {
    await page.goto("/");
    for (const [link, heading] of [
      ["Mitjans i metodologia", "Mitjans i metodologia"], ["Temes", "Temes"], ["Blindspot Radar", "Blindspot Radar"],
      ["Termòmetre de framing", "Termòmetre de framing"], ["Verificador", "Verificador"], ["Hemeroteca", "Hemeroteca"],
      ["Transparència", "Transparència"], ["Validador URL/vídeo", "Validador de notícies i vídeos"], ["Debat TV", "Debat TV · Segona pantalla"],
    ]) {
      await page.getByRole("navigation").getByRole("link", { name: link, exact: false }).first().click();
      await expect(page.getByRole("heading", { level: 1, name: heading })).toBeVisible();
    }
  });

  test("la fase 3 apareix com a pendent i el validador (fase 2) ja no", async ({ page }) => {
    await page.goto("/validador");
    await expect(page.getByRole("tab", { name: "URL" })).toBeVisible();
    await expect(page.getByText("Pendent · Fase 2")).toHaveCount(0);
    await page.goto("/debat-tv");
    await expect(page.getByText("Pendent · Fase 3")).toBeVisible();
  });

  test("una ruta inexistent mostra «No trobat»", async ({ page }) => {
    await page.goto("/aixo-no-existeix");
    await expect(page.getByRole("heading", { name: "No trobat" })).toBeVisible();
  });
});

test.describe("Premsa", () => {
  test("titulars: filtre per mitjà i cerca", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByText("60 titulars", { exact: true })).toBeVisible();
    await page.getByRole("combobox").selectOption({ label: "Ara" });
    await expect(page.getByText("5 titulars", { exact: true })).toBeVisible();
    await page.getByRole("combobox").selectOption({ label: "Tots els mitjans" });
    await page.getByPlaceholder("Cerca en titulars").fill("Rodalies");
    await expect(page.getByText(/^\d+ titulars$/)).toBeVisible();
    await expect(page.locator("li", { hasText: "Rodalies" }).first()).toBeVisible();
    await expect(page.getByText("sintètic").first()).toBeVisible();
  });

  test("mitjans: classificació revisada, justificada i desplegable", async ({ page }) => {
    await page.goto("/mitjans");
    await expect(page.getByText("Classificació revisada i auditable")).toBeVisible();
    await expect(page.locator("td span", { hasText: /^revisat$/ })).toHaveCount(20);
    await page.getByRole("cell", { name: "Ara ca" }).click();
    await expect(page.getByText("Valor assignat per la revisió humana (Pol, 2026-11-26)").first()).toBeVisible();
    await expect(page.getByText("No avaluada")).toBeVisible();                      // la fiabilitat no s'inventa
  });

  test("mitjans: classificació automàtica amb fonts (audiència del CEO + Wikidata) i valor publicat", async ({ page }) => {
    await page.goto("/mitjans");
    await page.getByRole("cell", { name: "El Mundo es" }).click();
    const auto = page.getByTestId("auto-classification");
    await expect(auto).toContainText("Classificació automàtica");
    await expect(auto).toContainText("audiència (CEO) +1");
    await expect(auto).toContainText("publicat +1");
  });

  test("IA local: la revisió d'etiquetes funciona al navegador i descarrega el fitxer", async ({ page }) => {
    await page.goto("/ia-local");
    const rows = [
      { id: "a", claim: "L'atur ha baixat.", context: "Context A", label: { claim_type: "xifra", tone: "assertiu", nuance: "cap", reason: "cap", evidence_quote: "", confidence: 0.9 }, needs_review: false },
      { id: "b", claim: "Gràcies a la reforma.", context: "Context B", label: { claim_type: "causal", tone: "assertiu", nuance: "veritat_a_mitges", reason: "causalitat_no_provada", evidence_quote: "Context B", confidence: 0.7 }, needs_review: true, review_reason: "matís" },
    ];
    await page.getByLabel("Fitxer d'etiquetes").setInputFiles({ name: "etiquetades.jsonl", mimeType: "application/x-ndjson", buffer: Buffer.from(rows.map((r) => JSON.stringify(r)).join("\n")) });
    await expect(page.getByTestId("label-row")).toHaveCount(1);
    await page.getByLabel("nuance de b").selectOption("cap");
    await page.getByRole("button", { name: "Confirma" }).click();
    await expect(page.getByText("No queda res per revisar")).toBeVisible();
    const download = page.waitForEvent("download");
    await page.getByRole("button", { name: /Descarrega/ }).click();
    expect((await download).suggestedFilename()).toBe("etiquetades-revisades.jsonl");
  });

  test("mitjans: proposta automàtica amb proves, sempre pendent de revisió humana", async ({ page }) => {
    await page.goto("/mitjans");
    await page.getByRole("cell", { name: "OKDiario es" }).click();
    const panel = page.getByTestId("outlet-proposal");
    await expect(panel).toBeVisible();
    await expect(panel.getByText("proposta automàtica — pendent de revisió humana")).toBeVisible();
    await expect(panel.getByText("ultradreta (+3)")).toBeVisible();                  // Wikidata P1387, amb l'enllaç a la font
    await expect(panel.getByRole("link", { name: "Q30901816 ↗" }).first()).toHaveAttribute("href", "https://www.wikidata.org/wiki/Q30901816");
    await expect(page.locator("td span", { hasText: /^revisat$/ })).toHaveCount(20);  // la proposta no canvia l'estat
  });

  test("temes: llista amb cobertura i detall amb framing", async ({ page }) => {
    await page.goto("/temes");
    const cards = page.locator("a[href^='/temes/']");
    await expect(cards).toHaveCount(7);
    await expect(page.getByText("Punt cec").first()).toBeVisible();
    await cards.first().click();
    await expect(page.getByRole("heading", { name: "Cobertura per eix" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Termòmetre de framing per mitjà" })).toBeVisible();
    await expect(page.locator("svg.recharts-surface[role='application']")).toBeVisible();                   // el gràfic s'ha pintat
    await expect(page.getByText("A qui es dona veu")).toBeVisible();
    await expect(page.getByText("regles · sense IA generativa").first()).toBeVisible();
  });

  test("temes: «Com s'explica» separa la classificació humana de l'anàlisi del text", async ({ page, problems }) => {
    await page.goto("/temes");
    await page.locator("a[href^='/temes/']").first().click();
    const section = page.getByTestId("explain-section");
    await expect(section.getByRole("heading", { name: "Com s'explica" })).toBeVisible();
    // dues capes en grups de columnes separats, cadascuna amb el seu origen
    await expect(section.getByText("Classificació del mitjà · valoració humana revisada")).toBeVisible();
    await expect(section.getByText("Anàlisi del text d'aquest titular · regles, sense IA generativa")).toBeVisible();
    await expect(page.getByTestId("explain-notice")).toContainText("aproximades");
    const rows = page.getByTestId("explain-row");
    expect(await rows.count()).toBeGreaterThanOrEqual(3);
    await expect(rows.first().getByTestId("col-human")).toContainText(/^[+-]?\d$/);          // valor humà del YAML (-3..+3)
    await expect(rows.first().getByText("revisat", { exact: true })).toBeVisible();
    await expect(rows.first().getByText("per Pol")).toBeVisible();
    await expect(section.getByTestId("activated-terms").first()).toBeVisible();              // termes que han activat l'enfocament
    await expect(section.getByTestId("focus-distribution")).toBeVisible();

    // l'ordre per defecte és neutre (cronològic): cap mitjà surt «dalt» només per l'ordre inicial
    await expect(section.getByTestId("sort-data")).toHaveAttribute("aria-pressed", "true");
    await expect(section.getByTestId("sort-order")).toContainText("ascendent");

    // ordenació per veus citades (descendent): el nombre de veus no augmenta; el botó actiu queda marcat
    const voicesResponse = page.waitForResponse((r) => r.url().includes("/explicacio") && r.url().includes("sort=veus") && r.url().includes("order=asc"));
    await section.getByTestId("sort-veus").click();
    await voicesResponse;
    await expect(section.getByTestId("sort-veus")).toHaveAttribute("aria-pressed", "true");
    await expect(section.getByTestId("sort-data")).toHaveAttribute("aria-pressed", "false");
    await section.getByTestId("sort-order").click();                                         // -> descendent
    await expect(section.getByTestId("sort-order")).toContainText("descendent");
    await expect(rows).not.toHaveCount(0);
    await expect.poll(async () => {
      const cells = await rows.locator("[data-testid=col-text-voices]").allInnerTexts();
      if (cells.length < 3) return false;                                                    // la taula s'ha tornat a pintar
      const n = cells.map((c) => (c.includes("cap font citada") ? 0 : c.split(",").length));
      return n.every((v, i) => i === 0 || v <= n[i - 1]);
    }).toBe(true);
    await section.getByTestId("sort-enfocament").click();
    await expect(section.getByTestId("sort-enfocament")).toHaveAttribute("aria-pressed", "true");
    await section.getByText("Límits d'aquesta anàlisi").click();
    await expect(section.getByText("Llistes de paraules: no entenen ironia")).toBeVisible();
    expect(problems).toEqual([]);
  });

  test("temes: un tema inexistent mostra un error clar", async ({ page }) => {
    await page.goto("/temes/99999");
    await expect(page.getByText("no existeix o ha sortit de la finestra")).toBeVisible();
  });

  test("blindspot: 4 alertes amb avís de prudència", async ({ page }) => {
    await page.goto("/blindspot");
    await expect(page.getByRole("article")).toHaveCount(4);
    await expect(page.getByText("Compte:")).toBeVisible();
    await expect(page.getByText("Ho cobreix").first()).toBeVisible();
    await expect(page.getByText("Centralisme ↔ Sobiranisme")).toBeVisible();
  });

  test("framing: rànquing, metodologia i avís de dades sintètiques", async ({ page }) => {
    await page.goto("/framing");
    await expect(page.getByText("NO reflecteixen el to real")).toBeVisible();
    await expect(page.getByText("Com es calcula")).toBeVisible();
    await expect(page.locator("svg.recharts-surface[role='application']")).toBeVisible();
    expect(await page.locator("tbody tr").count()).toBeGreaterThanOrEqual(19);
  });
});

test.describe("Verificador", () => {
  async function verifyExample(page: import("@playwright/test").Page, title: string) {
    await page.goto("/verificador");
    await page.getByLabel("Exemples").selectOption({ label: title });
    await expect(page.getByLabel("Text a verificar")).not.toHaveValue("");
    await page.getByRole("button", { name: "Verificar" }).click();
    await expect(page.getByRole("region", { name: "Resultat" })).toBeVisible();
  }

  test("dada correcta + opinió: targeta amb valor oficial i enllaç a la font", async ({ page }) => {
    await verifyExample(page, "Dada correcta + opinió");
    const cards = page.getByTestId("claim-card");
    await expect(cards).toHaveCount(2);
    const verdict = cards.first();
    await expect(verdict.getByText("Verdader", { exact: true })).toBeVisible();
    await expect(verdict.getByText("10,9 %").first()).toBeVisible();
    const link = verdict.getByRole("link", { name: /Font oficial: INE/ });
    await expect(link).toHaveAttribute("href", /ine\.es\/consul\/serie\.do\?s=EPA423474/);
    await expect(verdict.getByText("simulada")).toBeVisible();                        // dada de la demo: s'indica
    await expect(cards.nth(1).getByText("Opinió", { exact: true })).toBeVisible();                     // l'opinió no es verifica
    await expect(page.getByText("DEMO · dades oficials simulades")).toBeVisible();
  });

  test("xifra errònia → Enganyós; sense font → No verificable", async ({ page }) => {
    await page.goto("/verificador");
    await page.getByLabel("Text a verificar").fill("L'atur a Espanya és del 14% el tercer trimestre del 2026. El preu de la gasolina a Girona és de 1,62 euros el litre.");
    await page.getByRole("button", { name: "Verificar" }).click();
    const cards = page.getByTestId("claim-card");
    await expect(cards).toHaveCount(2);
    await expect(cards.first().getByText("Enganyós", { exact: true })).toBeVisible();
    await expect(cards.nth(1).getByText("No verificable", { exact: true })).toBeVisible();
    await expect(cards.nth(1).getByText("cal revisió humana")).toBeVisible();          // confiança baixa -> supervisió humana
  });

  test("falta context i llei del BOE", async ({ page }) => {
    await verifyExample(page, "Falta context (sense període ni territori)");
    await expect(page.getByText("Falta context", { exact: true }).first()).toBeVisible();
    await expect(page.getByText("no precisa el període")).toBeVisible();
    await verifyExample(page, "Llei (BOE) en castellà");
    await expect(page.getByRole("link", { name: /Font oficial: BOE/ })).toHaveAttribute("href", /boe\.es\/buscar\/act\.php\?id=BOE-A-2023-12203/);
  });

  test("detall d'evidència: camps, comprovacions, sèrie i regla", async ({ page }) => {
    await verifyExample(page, "Dada correcta + opinió");
    await page.getByRole("link", { name: "Veure evidència →" }).click();
    await expect(page.getByRole("heading", { level: 1, name: "Detall d'evidència" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Camps extrets" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Comprovacions del motor de regles" })).toBeVisible();
    await expect(page.getByText("2026T3").first()).toBeVisible();
    await expect(page.getByText("SIMULADA (demo)")).toBeVisible();
    await expect(page.getByText("config/verdict_rules.yaml")).toBeVisible();
    await expect(page.getByRole("heading", { name: "Sèrie oficial (darrers períodes)" })).toBeVisible();
  });

  test("l'historial enllaça amb els detalls i un id inexistent no peta", async ({ page }) => {
    await verifyExample(page, "Xifra errònia");
    await page.goto("/verificador");
    await expect(page.getByRole("heading", { name: "Verificacions recents" })).toBeVisible();
    await page.locator("section").filter({ hasText: "Verificacions recents" }).getByRole("link").first().click();
    await expect(page).toHaveURL(/\/verificador\/\d+$/);
    await page.goto("/verificador/999999");
    await expect(page.getByText("no existeix")).toBeVisible();
  });

  test("el botó queda desactivat amb un text massa curt", async ({ page }) => {
    await page.goto("/verificador");
    await page.getByLabel("Text a verificar").fill("curt");
    await expect(page.getByRole("button", { name: "Verificar" })).toBeDisabled();
  });
});

test.describe("Hemeroteca", () => {
  test("cerca full-text amb termes ressaltats", async ({ page }) => {
    await page.goto("/hemeroteca");
    await expect(page.getByText("Revisió humana obligatòria")).toBeVisible();
    await page.getByLabel("Cerca a les declaracions").fill("lloguers");
    const results = page.getByRole("region", { name: "Resultats de la cerca" });
    await expect(results.locator("mark").first()).toHaveText(/lloguers/i);
    await expect(results.locator("li")).toHaveCount(4);
  });

  test("fitxa d'actor: cronologia, possibles contradiccions i revisió humana", async ({ page }) => {
    await page.goto("/hemeroteca");
    await page.getByRole("link", { name: /Joan Serra/ }).click();
    await expect(page.getByRole("heading", { level: 1, name: /Joan Serra/ })).toBeVisible();
    expect(await page.getByTestId("timeline-item").count()).toBe(4);
    const cards = page.getByTestId("contradiction");
    await expect(cards).toHaveCount(2);
    await expect(cards.first().getByText("possible contradicció · pendent de revisió humana")).toBeVisible();
    await expect(cards.first().getByText("regles · sense IA generativa")).toBeVisible();

    // decisió humana: confirmar i desfer (la BD de l'E2E queda neta per al següent test)
    await cards.first().getByLabel("Nota de revisió").fill("Revisat a l'E2E");
    await cards.first().getByRole("button", { name: "Confirmar" }).click();
    await expect(cards.first().getByText("confirmada per una persona")).toBeVisible();
    await expect(cards.first().getByText(/Revisat per revisor local/)).toBeVisible();
    await page.reload();
    await expect(page.getByTestId("contradiction").first().getByText("confirmada per una persona")).toBeVisible();   // persistent
    await page.getByTestId("contradiction").first().getByRole("button", { name: "Tornar a pendent" }).click();
    // Text exacte de l'etiqueta d'estat: l'avís de l'API («…pendent de revisió humana. No és una conclusió.») també conté la frase
    // i, en estat pendent, un `getByText` per subcadena troba 2 elements (strict mode). Esperem que el botó de desfer desaparegui
    // perquè l'aserció no passi per una carrera abans que la UI es refresqui.
    const first = page.getByTestId("contradiction").first();
    await expect(first.getByText("possible contradicció · pendent de revisió humana", { exact: true })).toBeVisible();
    await expect(first.getByRole("button", { name: "Tornar a pendent" })).toHaveCount(0);
  });

  test("un actor inexistent mostra un missatge", async ({ page, problems }) => {
    await page.goto("/hemeroteca/ningu");
    await expect(page.getByText("Actor no trobat")).toBeVisible();
    problems.length = 0; // el 404 és esperat en aquest cas
  });
});

test.describe("Transparència", () => {
  test("mostra IA, metodologia, RGPD, supervisió i límits", async ({ page }) => {
    await page.goto("/transparencia");
    await expect(page.getByTestId("ai-effective")).toHaveText("rules");
    await expect(page.getByText("No: només regles deterministes")).toBeVisible();
    await expect(page.getByRole("heading", { name: "Dades personals i retenció (RGPD)" })).toBeVisible();
    await expect(page.getByRole("row", { name: /Textos enganxats i afirmacions/ })).toContainText("30 dies");
    await expect(page.getByRole("row", { name: /Informes del Validador/ })).toContainText("30 dies");
    await expect(page.getByRole("row", { name: /Informes del Validador/ })).toContainText("Mai el text de la notícia ni la transcripció");
    await expect(page.getByText("possibles contradiccions pendents de revisió")).toBeVisible();
    await expect(page.getByRole("heading", { name: "Limitacions conegudes" })).toBeVisible();
    await expect(page.getByText("El framing es calcula amb llistes de paraules")).toBeVisible();
  });

  test("el registre d'IA és exportable (CSV i JSON)", async ({ page, request }) => {
    await page.goto("/transparencia");
    const csv = page.getByRole("link", { name: "Exporta el registre (CSV)" });
    const json = page.getByRole("link", { name: "Exporta el registre (JSON)" });
    await expect(csv).toHaveAttribute("href", /format=csv/);
    await expect(json).toHaveAttribute("href", /format=json/);
    const r = await request.get("/api/compliance/ai-decisions?format=csv&limit=5");
    expect(r.ok()).toBeTruthy();
    expect(r.headers()["content-disposition"]).toContain("ai_decision_log.csv");
    expect((await r.text()).split("\n")[0]).toContain("provider");
    const j = await (await request.get("/api/compliance/ai-decisions?format=json&limit=3")).json();
    expect(j).toHaveLength(3);
  });

  test("la simulació de purga no esborra res", async ({ page }) => {
    await page.goto("/transparencia");
    await page.getByRole("button", { name: "Simula la purga ara" }).click();
    await expect(page.getByTestId("retention-result")).toContainText("s'esborrarien 0 titulars");
  });
});

test("l'API és en mode demo i amb IA de regles", async ({ request }) => {
  const h = await (await request.get("/api/health")).json();
  expect(h).toMatchObject({ status: "ok", mode: "demo", ai_effective: "rules", counts: { outlets: 20, articles: 60, actors: 5 } });
});

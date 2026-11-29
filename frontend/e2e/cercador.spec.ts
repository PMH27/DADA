import { expect, test } from "./fixtures";

test.describe("Cercador de posicionament (mode demo)", () => {
  test("el menú té només Titulars, Temes, Mitjans i Cercador; la resta funciona per URL", async ({ page }) => {
    await page.goto("/");
    const nav = page.getByRole("navigation", { name: "Navegació principal" });
    await expect(nav.getByRole("link")).toHaveCount(4);
    await expect(nav.getByRole("link", { name: "Validador URL/vídeo" })).toHaveCount(0);
    await expect(page.getByRole("link", { name: "Transparència i metodologia" }).first()).toBeVisible();
    await page.goto("/validador");
    await expect(page.getByRole("heading", { level: 1, name: "Validador de notícies i vídeos" })).toBeVisible();
  });

  test("cerca un tema i mostra el mapa, una fila per mitjà i els titulars com a prova", async ({ page }) => {
    await page.goto("/cercador");
    await page.getByLabel("Tema").fill("Rodalies");
    await page.getByRole("button", { name: "Cerca" }).click();
    await expect(page).toHaveURL(/q=Rodalies/);
    await expect(page.getByRole("note")).toContainText("no la línia editorial del mitjà");
    // a la demo cap mitjà té 3 titulars d'aquest tema analitzats per la IA: el mapa ho explica en lloc d'inventar-se una posició
    await expect(page.getByText("Encara no hi ha prou titulars analitzats per la IA")).toBeVisible();
    const rows = page.getByTestId("search-outlet");
    expect(await rows.count()).toBeGreaterThanOrEqual(2);
    await rows.first().locator("summary").click();
    const head = rows.first().getByTestId("search-headline").first();
    await expect(head).toBeVisible();
    await expect(rows.first().locator("blockquote").first()).toContainText("«");
    await expect(rows.first()).toContainText("Classificació general del mitjà");
  });

  test("es poden treure termes i una cerca sense resultats ho diu clarament", async ({ page }) => {
    await page.goto("/cercador?q=habitatge&days=90");
    const terms = page.getByTestId("search-terms");
    await expect(terms).toBeVisible();
    const first = terms.getByRole("button").first();
    const label = (await first.getAttribute("aria-label")) ?? "";
    await first.click();
    await expect(page).toHaveURL(/drop=/);
    await expect(terms.getByRole("button", { name: label })).toHaveCount(0);
    await page.goto("/cercador?q=xilofonistes&days=90");
    await expect(page.getByText("Cap titular sobre aquest tema en els últims 90 dies.")).toBeVisible();
  });

  test("amb prou titulars analitzats, el mapa dibuixa cada mitjà i en dona la taula equivalent", async ({ page }) => {
    const axis = (value: number, n: number) => ({ value, n, note: null });
    await page.route("**/api/search?**", (route) => route.fulfill({ json: {
      query: "habitatge", terms: { synonyms: [], ai: [] }, days: 90, total: 8, pending: 0, notice: "Aproximat i assistit per IA: prova.",
      map: [{ slug: "ara", name: "Ara", esquerra_dreta: -1, nacional: 2, n: 4 }, { slug: "el-mundo", name: "El Mundo", esquerra_dreta: 2, nacional: -1.5, n: 4 }],
      outlets: ["Ara", "El Mundo"].map((name, i) => ({
        slug: i ? "el-mundo" : "ara", name, n: 4, angles: [{ angle: "social", label: "Social", pct: 100 }], indeterminate: 0, pending: 0,
        axes: { esquerra_dreta: axis(i ? 2 : -1, 4), nacional: axis(i ? -1.5 : 2, 4) }, general: { esquerra_dreta: i ? 2 : -1, nacional: i ? -2 : 3 },
        headlines: [],
      })),
    } }));
    await page.goto("/cercador?q=habitatge&days=90");
    const map = page.getByTestId("position-map");
    await expect(map).toBeVisible();
    await expect(map.locator(".recharts-scatter-symbol")).toHaveCount(2);
    await expect(map.getByRole("cell", { name: "El Mundo" })).toBeVisible();
    await expect(map.getByRole("cell", { name: "-1.5" })).toBeVisible();
  });
});

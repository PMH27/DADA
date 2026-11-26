import { expect, test } from "./fixtures";

// Aquest fitxer s'executa l'ÚLTIM (ordre alfabètic, workers: 1): desar una captura afegeix un titular a la BD de l'E2E,
// i `screens.spec.ts` comprova els recomptes de la demo (60 titulars, 7 temes).

// Titular i URL ÚNICS per execució: el test és idempotent encara que la BD de l'E2E no s'hagi netejat (`npx playwright test` directe).
const run = Date.now();
const payload = {
  title: `Los alquileres suben un 8 % en Barcelona durante 2026 (captura ${run})`,
  summary: "Según el INE, el alquiler medio en Barcelona sube un 8 % el tercer trimestre del 2026.",
  url: `https://www.elperiodico.com/es/barcelona/alquileres-suben-barcelona-${run}.html?utm_source=tw`,
  published_at: "2026-11-25T21:56:10+01:00",
};

test.describe("Captura des del navegador (El Periódico / Público)", () => {
  test("mostra el bookmarklet i l'estat buit", async ({ page, problems }) => {
    await page.goto("/captura");
    await expect(page.getByRole("heading", { level: 1, name: "Captura des del navegador" })).toBeVisible();
    await expect(page.getByTestId("capture-empty")).toBeVisible();
    await expect(page.getByTestId("bookmarklet")).toHaveAttribute("href", /^javascript:\(function\(\)\{/);
    await expect(page.getByLabel("Codi del bookmarklet")).toHaveValue(/localhost:5180\/captura/);
    expect(problems).toEqual([]);
  });

  test("revisa i desa una captura d'El Periódico; la segona vegada és duplicada", async ({ page, request, problems }) => {
    const hash = "#" + encodeURIComponent(JSON.stringify(payload));
    const before = (await (await request.get("/api/health")).json()).counts.articles as number;
    await page.goto("/captura" + hash);
    await expect(page.getByTestId("capture-form")).toBeVisible();
    await expect(page.getByLabel("Titular")).toHaveValue(payload.title);
    await expect(page.getByText("Només es desen aquests quatre camps")).toBeVisible();
    await page.getByRole("button", { name: "Desa a DADA" }).click();
    const result = page.getByTestId("capture-result");
    await expect(result).toContainText("Desat · El Periódico");
    await expect(result).toContainText("verificables");
    await expect(result).toContainText("El cos de l'article no s'envia ni es desa");
    await expect.poll(() => page.url()).not.toContain("#");           // el fragment (les dades) s'esborra de la barra

    // el titular ja és al comparador (un titular més a la BD) i una segona captura no duplica res
    expect((await (await request.get("/api/health")).json()).counts.articles).toBe(before + 1);
    const second = await request.post("/api/segments", { headers: { "X-DADA-Client": "capture" }, data: payload });
    expect((await second.json()).status).toBe("duplicate");
    expect(problems).toEqual([]);
  });

  test("un fragment invàlid mostra l'estat buit i un domini aliè mostra un error clar", async ({ page, problems }) => {
    await page.goto("/captura#xxx-no-es-json");
    await expect(page.getByTestId("capture-empty")).toBeVisible();

    const foreign = { ...payload, title: "Titular d'un web que no és un mitjà del catàleg", url: "https://web-qualsevol.example/noticia.html" };
    await page.goto("/captura#" + encodeURIComponent(JSON.stringify(foreign)));
    await page.getByRole("button", { name: "Desa a DADA" }).click();
    await expect(page.getByRole("alert")).toContainText("No s'ha pogut desar");
    problems.length = 0; // el 422 és esperat en aquest cas
  });

  test("una segona captura a la mateixa finestra substitueix l'esborrany (hashchange)", async ({ page }) => {
    const a = { ...payload, title: "Primera captura de prova de la finestra", url: `https://www.publico.es/politica/primera-${run}.html` };
    const b = { ...payload, title: "Segona captura de prova de la finestra", url: `https://www.publico.es/politica/segona-${run}.html` };
    await page.goto("/captura#" + encodeURIComponent(JSON.stringify(a)));
    await expect(page.getByLabel("Titular")).toHaveValue(a.title);
    await page.evaluate((h) => { window.location.hash = h; }, encodeURIComponent(JSON.stringify(b)));
    await expect(page.getByLabel("Titular")).toHaveValue(b.title);          // sense recarregar la pàgina
  });

  test("l'endpoint rebutja una petició sense la capçalera de client i un cos d'article", async ({ request }) => {
    expect((await request.post("/api/segments", { data: payload })).status()).toBe(403);
    const withBody = await request.post("/api/segments", { headers: { "X-DADA-Client": "capture" }, data: { ...payload, body: "text sencer" } });
    expect(withBody.status()).toBe(422);
  });
});

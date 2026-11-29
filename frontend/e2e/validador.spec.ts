import { expect, test } from "./fixtures";

const SUMMARY_TAG = "resum extractiu per regles (TextRank) — sense IA";
const CONTRADICTION = "possible contradicció — pendent de revisió humana";

test.describe("Validador de notícies i vídeos (mode demo)", () => {
  test.beforeEach(async ({ page }) => {
    await page.goto("/validador");
    await expect(page.getByRole("heading", { level: 1, name: "Validador de notícies i vídeos" })).toBeVisible();
  });

  test("pestanyes accessibles: URL, Vídeo i Text (també amb el teclat)", async ({ page }) => {
    const tabs = page.getByRole("tab");
    await expect(tabs).toHaveText(["URL", "Vídeo", "Text"]);
    await expect(page.getByRole("tab", { name: "URL" })).toHaveAttribute("aria-selected", "true");
    await page.getByRole("tab", { name: "URL" }).focus();
    await page.keyboard.press("ArrowRight");
    await expect(page.getByRole("tab", { name: "Vídeo" })).toHaveAttribute("aria-selected", "true");
    await expect(page.getByLabel("Enllaç del vídeo (YouTube)")).toBeVisible();
    await page.getByRole("tab", { name: "Text" }).click();
    await expect(page.getByLabel("Text de la notícia")).toBeVisible();
    await expect(page.getByRole("button", { name: "Analitza" })).toBeDisabled(); // text massa curt
  });

  test("URL d'una notícia: veredictes, font oficial, resum sense IA, Hemeroteca i exportació", async ({ page, problems }) => {
    await page.getByLabel("Exemples de URL").selectOption({ label: "Notícia d'economia (3 afirmacions verificables)" });
    await page.getByRole("button", { name: "Analitza" }).click();

    const report = page.getByTestId("validator-report");
    await expect(report.getByRole("heading", { level: 2, name: "L'atur baixa al tercer trimestre" })).toBeVisible();
    await expect(report.getByText("Diari Demo")).toBeVisible();
    const claims = page.getByTestId("validator-claim");
    await expect(claims).toHaveCount(3);
    await expect(claims.nth(0)).toContainText("Verdader");
    await expect(claims.nth(1)).toContainText("Enganyós");

    // font oficial amb enllaç extern i marca de dada simulada (demo)
    const ine = claims.nth(0).getByRole("link", { name: /Font oficial: INE/ });
    await expect(ine).toHaveAttribute("href", /ine\.es/);
    await expect(ine).toHaveAttribute("target", "_blank");
    await expect(ine).toHaveAttribute("rel", /noopener/);
    await expect(claims.nth(0).getByText("simulada")).toBeVisible();

    // resum extractiu i transparència: cap IA generativa
    await expect(page.getByTestId("validator-summary").getByText(SUMMARY_TAG)).toBeVisible();
    await expect(page.getByTestId("ai-tag")).toHaveCount(0);
    await expect(report.getByText("regles · sense IA generativa").first()).toBeVisible();

    // Hemeroteca: sempre «pendent de revisió humana»
    const panel = page.getByTestId("crossref-panel");
    await expect(panel).toHaveCount(1);
    await expect(panel).toContainText(CONTRADICTION);
    await expect(panel.getByRole("link", { name: /Marta Vidal/ })).toHaveAttribute("href", "/hemeroteca/marta-vidal-demo");
    await expect(panel).toContainText("no una conclusió");

    // exportació
    const run = new URL(page.url()).searchParams.get("run");
    expect(run).toMatch(/^\d+$/);
    for (const [name, ext] of [["JSON", "json"], ["CSV", "csv"], ["Markdown", "md"]] as const) {
      const link = report.getByRole("link", { name, exact: true });
      await expect(link).toHaveAttribute("href", `/api/validator/runs/${run}/export?format=${ext}`);
    }
    const csv = await page.request.get(`/api/validator/runs/${run}/export?format=csv`);
    expect(csv.headers()["content-disposition"]).toContain(`validacio-${run}.csv`);
    expect(await csv.text()).toContain("official_url");
    const json = await (await page.request.get(`/api/validator/runs/${run}/export?format=json`)).json();
    expect(json).not.toHaveProperty("transcript");
    expect(json.claims).toHaveLength(3);

    // l'informe es pot reobrir des de la BD (la URL porta ?run=)
    await page.reload();
    await expect(page.getByTestId("validator-claim")).toHaveCount(3);
    await expect(page.getByTestId("validator-summary").getByText(SUMMARY_TAG)).toBeVisible();
    expect(problems).toEqual([]);
  });

  test("notícia de pagament: s'analitza només la part pública i s'avisa", async ({ page }) => {
    await page.getByLabel("Exemples de URL").selectOption({ label: "Notícia de pagament (només part pública)" });
    await page.getByRole("button", { name: "Analitza" }).click();
    const notice = page.getByTestId("access-notice");
    await expect(notice).toContainText("Només s'ha analitzat la part pública");
    await expect(page.getByTestId("validator-summary")).toContainText("No es resumeix un contingut de pagament");
  });

  test("accés bloquejat: avís clar, res desat i camí per enganxar el text", async ({ page }) => {
    await page.getByLabel("Exemples de URL").selectOption({ label: "Mitjà que bloqueja l'accés (403)" });
    await page.getByRole("button", { name: "Analitza" }).click();
    const notice = page.getByTestId("access-notice");
    await expect(notice).toContainText("bloquejat");
    await expect(notice).toContainText("No s'ha desat res");
    await expect(page.getByTestId("validator-claim")).toHaveCount(0);
    await expect(page.getByRole("link", { name: "JSON", exact: true })).toHaveCount(0);
    expect(new URL(page.url()).searchParams.has("run")).toBe(false);

    await notice.getByRole("button", { name: "Enganxa el text de la notícia" }).click();
    await expect(page.getByRole("tab", { name: "Text" })).toHaveAttribute("aria-selected", "true");
    await expect(page.getByLabel("Adreça original (opcional)")).toHaveValue(/bloquejat/);
  });

  test("text enganxat: veredictes sense cap petició de xarxa", async ({ page }) => {
    await page.getByRole("tab", { name: "Text" }).click();
    await page.getByRole("button", { name: "Exemple: text enganxat" }).click();
    await page.getByLabel("Orador (opcional)").selectOption({ label: "Marta Vidal (demo)" });
    await page.getByRole("button", { name: "Analitza" }).click();
    const claims = page.getByTestId("validator-claim");
    await expect(claims.first()).toBeVisible();
    await expect(page.getByTestId("validator-report").getByText("Enganyós").first()).toBeVisible();
    await expect(page.getByText("indicat per tu").first()).toBeVisible();
    await expect(page.getByTestId("validator-transcript")).toHaveCount(0);
  });

  test("vídeo d'exemple de la demo: transcripció i afirmacions amb el segon", async ({ page }) => {
    await page.getByRole("tab", { name: "Vídeo" }).click();
    await page.getByRole("button", { name: /Exemple: Debat d'economia/ }).click();
    await page.getByRole("button", { name: "Analitza" }).click();
    await expect(page.getByRole("heading", { level: 2, name: "Debat d'economia (demostració)" })).toBeVisible();
    const tr = page.getByTestId("validator-transcript");
    await expect(tr).toContainText("Segons l'INE");
    await expect(page.getByTestId("validator-claim").first()).toContainText("0:04");
  });

  test("transcripció amb marques de temps: enllaços a YouTube en pestanya nova, sense embed", async ({ page, context }) => {
    await context.route("**://www.youtube.com/**", (route) => route.fulfill({ status: 200, contentType: "text/html", body: "<title>YouTube (simulat)</title>" }));
    await page.getByRole("tab", { name: "Vídeo" }).click();
    await page.getByRole("button", { name: "Exemple: transcripció amb marques de temps" }).click();
    await page.getByRole("button", { name: "Analitza" }).click();

    const first = page.getByTestId("validator-claim").first();
    const link = first.getByRole("link", { name: /0:04/ });
    await expect(link).toHaveAttribute("href", "https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=4s");
    await expect(link).toHaveAttribute("target", "_blank");
    await expect(link).toHaveAttribute("rel", /noreferrer/);
    await expect(page.locator("iframe")).toHaveCount(0); // cap embed ni script de YouTube

    const lineLink = page.getByTestId("validator-transcript").getByRole("link", { name: /0:20/ });
    await expect(lineLink).toHaveAttribute("href", "https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=20s");
    const [popup] = await Promise.all([context.waitForEvent("page"), lineLink.click()]);
    expect(popup.url()).toContain("watch?v=dQw4w9WgXcQ&t=20s");
    await popup.close();
    await expect(page.getByRole("heading", { level: 1, name: "Validador de notícies i vídeos" })).toBeVisible(); // la pestanya original no ha navegat
  });

  test("puja d'un fitxer .vtt: es llegeix al navegador i s'analitza", async ({ page }) => {
    await page.getByRole("tab", { name: "Vídeo" }).click();
    const vtt = "WEBVTT\n\n1\n00:00:02.000 --> 00:00:08.000\nSegons l'INE, l'atur a Espanya és del 14% el tercer trimestre del 2026.\n";
    await page.getByLabel("Fitxer de transcripció").setInputFiles({ name: "debat.vtt", mimeType: "text/vtt", buffer: Buffer.from(vtt) });
    await expect(page.getByLabel("Transcripció (enganxada o pujada)")).toHaveValue(/Segons l'INE/);
    await page.getByRole("button", { name: "Analitza" }).click();
    await expect(page.getByTestId("validator-claim")).toHaveCount(1);
    await expect(page.getByTestId("validator-claim").first()).toContainText("Enganyós");
  });

  test("transcripció amb diversos parlants: assignació «Parlant → actor» abans de verificar", async ({ page }) => {
    await page.getByRole("tab", { name: "Vídeo" }).click();
    const vtt = [
      "WEBVTT", "",
      "00:00:01.000 --> 00:00:06.000", "<v SPEAKER_00>Segons l'INE, l'atur a Espanya és del 10,9% el tercer trimestre del 2026.", "",
      "00:00:07.000 --> 00:00:12.000", "<v Marta Vidal>L'atur a Espanya és del 14% el tercer trimestre del 2026.", "",
    ].join("\n");
    await page.getByLabel("Transcripció (enganxada o pujada)").fill(vtt);
    const group = page.getByRole("group", { name: "Parlants (2)" });
    await expect(group).toBeVisible();
    await expect(group.getByLabel(/Marta Vidal/)).toHaveValue("marta-vidal-demo"); // suggerit pel nom de l'etiqueta
    await expect(group.getByLabel(/SPEAKER_00/)).toHaveValue("");
    await group.getByLabel(/SPEAKER_00/).selectOption({ label: "Joan Serra (demo)" });
    await page.getByRole("button", { name: "Analitza" }).click();

    const claims = page.getByTestId("validator-claim");
    await expect(claims).toHaveCount(2);
    await expect(claims.nth(0)).toContainText("SPEAKER_00");
    await expect(claims.nth(0)).toContainText("Joan Serra (demo)");
    await expect(claims.nth(0)).toContainText("parlant assignat per tu");
    await expect(claims.nth(1)).toContainText("Marta Vidal (demo)");
    await expect(page.getByTestId("validator-speakers")).toContainText("SPEAKER_00");
  });

  test("transcripció automàtica: un fitxer d'àudio omple la transcripció amb parlants i es pot verificar", async ({ page }) => {
    await page.getByRole("tab", { name: "Vídeo" }).click();
    const box = page.getByTestId("auto-transcribe");
    await expect(box).toBeVisible();
    await box.getByLabel("Fitxer d'àudio o vídeo per transcriure").setInputFiles({ name: "debat.mp3", mimeType: "audio/mpeg", buffer: Buffer.from("ID3-demo") });
    await expect(page.getByTestId("transcription-status")).toContainText("2 parlants");
    await expect(page.getByTestId("transcription-status")).toContainText("Mode demo");
    await expect(page.getByLabel("Transcripció (enganxada o pujada)")).toHaveValue(/<v Parlant 1>/);
    await expect(page.getByRole("group", { name: "Parlants (2)" })).toBeVisible();
    await page.getByRole("button", { name: "Analitza" }).click();
    await expect(page.getByTestId("validator-claim")).toHaveCount(2);
    await expect(page.getByTestId("validator-claim").first()).toContainText("Parlant 2");
  });

  test("transcripció d'un enllaç: queda a la cua fins que l'ordinador la fa", async ({ page }) => {
    await page.getByRole("tab", { name: "Vídeo" }).click();
    await page.getByLabel("Enllaç del vídeo (YouTube)").fill("https://www.youtube.com/watch?v=dQw4w9WgXcQ");
    await page.getByRole("button", { name: "Transcriu l'enllaç amb el meu ordinador" }).click();
    await expect(page.getByTestId("transcription-status")).toContainText("esperant el teu ordinador");
    await expect(page.getByTestId("worker-help")).toContainText("treballador.ps1");
    // una transcripció llarga no es perd si es recarrega la pàgina: la feina es recorda i se'n continua el seguiment
    await page.reload();
    await page.getByRole("tab", { name: "Vídeo" }).click();
    await expect(page.getByTestId("transcription-status")).toContainText("esperant el teu ordinador");
  });
});

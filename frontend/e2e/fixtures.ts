import { expect, test as base } from "@playwright/test";

/** `test` amb vigilància d'errors: cap pàgina pot llançar errors JS, errors de consola ni respostes d'API >= 400. */
export const test = base.extend<{ problems: string[] }>({
  problems: async ({ page }, use) => {
    const problems: string[] = [];
    page.on("pageerror", (e) => problems.push(`pageerror: ${e.message}`));
    page.on("console", (m) => {
      if (m.type() === "error") problems.push(`console.error: ${m.text()}`);
    });
    page.on("response", (r) => {
      if (r.url().includes("/api/") && r.status() >= 400) problems.push(`HTTP ${r.status()} ${r.url()}`);
    });
    await use(problems);
    expect(problems, "errors detectats durant el test").toEqual([]);
  },
});

export { expect };

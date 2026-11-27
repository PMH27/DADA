import { useMutation, useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";

import { apiUrl, downloadAuthed, getAdminToken } from "../../shared/api/base";
import { api, type Overview, type RetentionReport } from "../../shared/api/client";

const RETENTION_KEY: Record<string, keyof Overview["data_protection"]["retention"]> = {
  articles_days: "articles_days", segments_days: "segments_days", ai_log_days: "ai_log_days",
};

const LOG_CSV = "/api/compliance/ai-decisions?format=csv&limit=100000";
const LOG_JSON = "/api/compliance/ai-decisions?format=json&limit=100000";

/** Amb token d'administració l'enllaç baixa el fitxer amb `Authorization` (un `<a href>` no pot enviar capçaleres); sense token, enllaç normal. */
function authedDownload(path: string, filename: string) {
  return (e: React.MouseEvent) => {
    if (!getAdminToken()) return;
    e.preventDefault();
    downloadAuthed(path, filename).catch(() => window.alert("No s'ha pogut baixar el registre: comprova el token d'administració."));
  };
}

function Section({ title, children, id }: { title: string; children: React.ReactNode; id: string }) {
  return (
    <section id={id} className="mb-6 rounded-lg border border-slate-200 bg-white p-5">
      <h2 className="mb-3 text-base font-semibold">{title}</h2>
      {children}
    </section>
  );
}

export function TransparencyPage() {
  const q = useQuery({ queryKey: ["overview"], queryFn: () => api<Overview>("/api/compliance/overview") });
  const dry = useMutation({ mutationFn: () => api<RetentionReport>("/api/compliance/retention/run?dry_run=true", { method: "POST" }) });

  if (q.isLoading) return <p className="text-slate-500">Carregant…</p>;
  if (q.isError || !q.data) return <p className="text-red-700">No s'ha pogut carregar la informació de transparència.</p>;
  const o = q.data;
  const m = o.methodology;
  const ret = o.data_protection.retention;

  return (
    <div className="max-w-4xl">
      <h1 className="text-xl font-bold">Transparència</h1>
      <p className="mb-6 text-sm text-slate-600">
        Com funciona DADA, què fa la IA i què no, quines dades guarda i durant quant de temps. Compleix els requisits de
        transparència del Reglament Europeu d'IA (AI Act, art. 50) i el RGPD. <em>Orientació tècnica, no assessorament jurídic.</em>
      </p>

      <Section id="principis" title="Principis">
        <ul className="list-inside list-disc space-y-1 text-sm text-slate-700">{o.principles.map((p) => <li key={p}>{p}</li>)}</ul>
      </Section>

      <Section id="ia" title="Intel·ligència artificial">
        <dl className="grid max-w-xl grid-cols-2 gap-x-6 gap-y-1 text-sm">
          <dt className="text-slate-500">Proveïdor actiu</dt><dd className="font-semibold" data-testid="ai-effective">{o.ai.effective}{o.ai.effective !== o.ai.requested && ` (demanat: ${o.ai.requested})`}</dd>
          <dt className="text-slate-500">Model</dt><dd>{o.ai.model ?? "—"}</dd>
          <dt className="text-slate-500">Versió del prompt</dt><dd>{o.ai.prompt_version ?? "—"}</dd>
          <dt className="text-slate-500">IA generativa</dt><dd>{o.ai.generative ? "Sí (etiquetada a la UI)" : "No: només regles deterministes"}</dd>
          <dt className="text-slate-500">Decisions registrades</dt><dd>{o.ai.decisions_logged} ({o.ai.ai_assisted_decisions} assistides per IA)</dd>
        </dl>
        {o.ai.warning && <p className="mt-2 rounded bg-amber-50 p-2 text-xs text-amber-900">{o.ai.warning}</p>}
        <h3 className="mb-1 mt-4 text-sm font-semibold">Proveïdors disponibles (<code>AI_PROVIDER</code>)</h3>
        <ul className="space-y-1 text-sm text-slate-700">
          {o.ai.providers.map((p) => <li key={p.id}><code className="mr-2 rounded bg-slate-100 px-1.5">{p.id}</code>{p.description}</li>)}
        </ul>
        <div className="mt-4 flex flex-wrap gap-3">
          <a className="rounded bg-slate-900 px-3 py-2 text-sm font-semibold text-white" href={apiUrl(LOG_CSV)} download onClick={authedDownload(LOG_CSV, "ai_decision_log.csv")}>Exporta el registre (CSV)</a>
          <a className="rounded border border-slate-300 px-3 py-2 text-sm font-semibold" href={apiUrl(LOG_JSON)} download onClick={authedDownload(LOG_JSON, "ai_decision_log.json")}>Exporta el registre (JSON)</a>
        </div>
      </Section>

      <Section id="metodologia" title="Metodologia">
        <ul className="space-y-2 text-sm text-slate-700">
          <li><b>Framing:</b> {Math.round(m.framing.weights.clickbait * 100)}% clickbait + {Math.round(m.framing.weights.evaluative * 100)}% valoratius + {Math.round(m.framing.weights.emotional * 100)}% emocional.</li>
          <li><b>Temes:</b> TF-IDF, finestra de {m.clustering.window_hours} h, llindar de similitud {m.clustering.similarity_threshold}.</li>
          <li><b>Blindspot:</b> alerta si una banda cobreix ≥ {Math.round(m.blindspot.thresholds.high_coverage * 100)}% i l'altra ≤ {Math.round(m.blindspot.thresholds.low_coverage * 100)}%.</li>
          <li><b>Veredictes:</b> taxes exacte ±{m.verdict_rules.rate.exact_abs} pp / imprecís ±{m.verdict_rules.rate.imprecise_abs} pp; nivells ±{m.verdict_rules.level.exact_rel * 100}% / ±{m.verdict_rules.level.imprecise_rel * 100}%. Per sota del {m.verdict_rules.review_below * 100}% de confiança, cal revisió humana.</li>
          <li><b>Mitjans:</b> classificats per persones, amb justificació; vegeu <Link className="underline" to="/mitjans">Mitjans i metodologia</Link>.</li>
        </ul>
        <h3 className="mb-1 mt-4 text-sm font-semibold">Fonts oficials</h3>
        <ul className="grid gap-1 text-sm text-slate-700 md:grid-cols-2">
          {m.indicators.map((i) => <li key={i.id}>{i.name} <span className="text-xs text-slate-400">({i.source}{i.live ? "" : " · només demo"})</span></li>)}
          <li>Normativa: BOE (legislación consolidada) i DOGC (dades obertes)</li>
        </ul>
      </Section>

      <Section id="rgpd" title="Dades personals i retenció (RGPD)">
        <p className="mb-3 text-sm text-slate-700">{o.data_protection.local_only} Mode actual: <b>{o.data_protection.mode}</b>.</p>
        <table className="w-full border-collapse text-sm">
          <thead className="text-left text-xs uppercase text-slate-500"><tr><th className="py-1 pr-3">Dades</th><th className="py-1 pr-3">Contingut</th><th className="py-1 pr-3">Dades personals</th><th className="py-1">Retenció</th></tr></thead>
          <tbody>
            {o.data_protection.stores.map((s) => (
              <tr key={s.name} className="border-t border-slate-100 align-top">
                <td className="py-2 pr-3 font-medium">{s.name}</td><td className="py-2 pr-3 text-slate-600">{s.contents}</td>
                <td className="py-2 pr-3 text-slate-600">{s.personal_data}</td>
                <td className="py-2">{RETENTION_KEY[s.retention] ? `${ret[RETENTION_KEY[s.retention]]} dies` : s.retention}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <div className="mt-4 flex items-center gap-3">
          <button className="rounded border border-slate-300 px-3 py-2 text-sm font-semibold disabled:opacity-40" disabled={dry.isPending} onClick={() => dry.mutate()}>Simula la purga ara</button>
          {dry.isError && <span role="alert" className="text-sm text-red-700">Només per a l'administració: introdueix el token (a dalt a la dreta).</span>}
          {dry.data && (
            <span className="text-sm text-slate-600" data-testid="retention-result">
              Simulació: s'esborrarien {dry.data.deleted.articles} titulars, {dry.data.deleted.segments} textos, {dry.data.deleted.claims} afirmacions, {dry.data.deleted.validation_runs ?? 0} informes del validador i {dry.data.deleted.ai_decisions} decisions d'IA.
            </span>
          )}
        </div>
        <p className="mt-2 text-xs text-slate-400">La purga real s'executa cada dia a les 03:30 (UTC).</p>
      </Section>

      <Section id="supervisio" title="Supervisió humana">
        <ul className="space-y-1 text-sm text-slate-700">
          <li><b>{o.human_oversight.pending_contradictions}</b> possibles contradiccions pendents de revisió → <Link className="underline" to="/hemeroteca">Hemeroteca</Link></li>
          <li><b>{o.human_oversight.verdicts_needing_review}</b> veredictes marcats «cal revisió humana» → <Link className="underline" to="/verificador">Verificador</Link></li>
          <li><b>{o.human_oversight.outlets_provisional}</b> de {o.human_oversight.outlets_total} mitjans amb classificació provisional (sense revisar)</li>
        </ul>
      </Section>

      <Section id="limitacions" title="Limitacions conegudes">
        <ul className="list-inside list-disc space-y-1 text-sm text-slate-700">{o.limitations.map((l) => <li key={l}>{l}</li>)}</ul>
      </Section>
    </div>
  );
}

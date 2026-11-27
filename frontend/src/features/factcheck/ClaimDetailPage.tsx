import { useQuery } from "@tanstack/react-query";
import { Link, useParams, useSearchParams } from "react-router-dom";

import { withKey } from "../../shared/api/base";
import { api, ApiError, type ClaimDetail } from "../../shared/api/client";
import { MethodTag } from "../../shared/ui/Badges";
import { fmtNumber, VERDICT_STYLE, VerdictBadge } from "../../shared/ui/VerdictCard";

const SLOT_LABEL: Record<string, string> = {
  metric: "Indicador", territory: "Territori", period: "Període", value: "Valor", unit: "Unitat", comparator: "Comparador", engine: "Motor", norm: "Norma",
};

export function ClaimDetailPage() {
  const { id } = useParams();
  const [params] = useSearchParams();
  const key = params.get("k"); // només en remot: clau d'accés de l'afirmació
  const q = useQuery({
    queryKey: ["claim", id, key], queryFn: () => api<ClaimDetail>(withKey(`/api/factcheck/claims/${id}`, key)), retry: false,
  });

  if (q.isLoading) return <p className="text-slate-500">Carregant…</p>;
  if (q.isError || !q.data) {
    const gone = q.error instanceof ApiError && q.error.status === 404;
    return (
      <div>
        <p className="text-red-700">{gone ? "Aquesta afirmació no existeix (potser s'ha purgat per retenció)." : "No s'ha pogut carregar l'evidència."}</p>
        <Link className="underline" to="/verificador">Tornar al verificador</Link>
      </div>
    );
  }
  const d = q.data;
  const det = d.details;
  const points = det.series_points ?? [];
  const slots = Object.entries(d.slots).filter(([, v]) => v !== null && v !== "");
  const engine = String(d.slots.engine ?? "rules");

  return (
    <div className="max-w-4xl">
      <Link className="text-sm text-slate-500 hover:underline" to="/verificador">← Verificador</Link>
      <div className="mb-1 mt-2 flex flex-wrap items-center gap-2">
        <h1 className="text-xl font-bold">Detall d'evidència</h1>
        {d.label && <VerdictBadge label={d.label} />}
        {d.confidence != null && <span className="text-xs text-slate-500">confiança {Math.round(d.confidence * 100)}%</span>}
        {d.needs_review && <span className="rounded bg-violet-100 px-2 py-0.5 text-[10px] font-bold uppercase text-violet-800">cal revisió humana</span>}
        <MethodTag provider={engine === "llm" ? "llm" : "rules"} />
      </div>
      <blockquote className={`my-3 rounded border-l-4 bg-white p-4 font-medium ${d.label ? VERDICT_STYLE[d.label].bar : "border-slate-300"}`}>«{d.text}»</blockquote>
      {d.rationale && <p className="mb-6 text-sm text-slate-700">{d.rationale}</p>}

      <div className="grid gap-4 md:grid-cols-2">
        <section className="rounded-lg border border-slate-200 bg-white p-4">
          <h2 className="mb-2 text-sm font-semibold">Camps extrets</h2>
          <table className="w-full text-sm"><tbody>
            {slots.map(([k, v]) => (
              <tr key={k} className="border-t border-slate-100"><th className="py-1 pr-3 text-left font-normal text-slate-500">{SLOT_LABEL[k] ?? k}</th><td className="py-1 font-medium">{String(v)}</td></tr>
            ))}
            {slots.length === 0 && <tr><td className="text-slate-400">Cap camp estructurat.</td></tr>}
          </tbody></table>
          <p className="mt-2 text-[11px] text-slate-400">Els camps els extreu la IA o les regles i es validen contra el text; mai són xifres oficials.</p>
        </section>

        <section className="rounded-lg border border-slate-200 bg-white p-4">
          <h2 className="mb-2 text-sm font-semibold">Font oficial consultada</h2>
          {det.indicator_name && <p className="text-sm font-medium">{det.indicator_name}</p>}
          {det.match && <p className="mb-2 text-xs text-slate-500">{det.match}</p>}
          <ul className="space-y-2 text-sm">
            {(det.sources ?? []).map((s) => (
              <li key={s.series_id + s.api_url}>
                <a className="font-semibold text-indigo-700 underline" href={s.human_url} target="_blank" rel="noreferrer noopener">{s.source_name} · {s.series_id} ↗</a>
                <div className="text-xs text-slate-500">
                  consultada {new Date(s.queried_at).toLocaleString("ca-ES")}
                  {s.simulated && " · SIMULADA (demo)"}{s.from_cache && " · des de la memòria cau"}{s.stale && " · cau caducada"}
                </div>
                {!s.api_url.startsWith("fixture://") && <div className="break-all text-[11px] text-slate-400">{s.api_url}</div>}
              </li>
            ))}
            {(det.sources ?? []).length === 0 && <li className="text-slate-400">No s'ha consultat cap font (sense indicador aplicable).</li>}
          </ul>
        </section>
      </div>

      <section className="mt-4 rounded-lg border border-slate-200 bg-white p-4">
        <h2 className="mb-2 text-sm font-semibold">Comprovacions del motor de regles</h2>
        <ul className="space-y-1 text-sm">
          {(det.checks ?? []).map((c) => (
            <li key={c.name} className="flex gap-2">
              <span className={c.passed === true ? "text-emerald-600" : c.passed === false ? "text-red-600" : "text-slate-400"}>{c.passed === true ? "✔" : c.passed === false ? "✘" : "–"}</span>
              <span className="w-24 shrink-0 font-medium">{c.name}</span><span className="text-slate-600">{c.detail}</span>
            </li>
          ))}
        </ul>
        <p className="mt-3 text-xs text-slate-500">
          Regla aplicada: <code>{det.rule}</code>. Toleràncies configurables a <code>config/verdict_rules.yaml</code> (taxes: exacte ±{d.rules.rate.exact_abs} pp,
          imprecís ±{d.rules.rate.imprecise_abs} pp; nivells: ±{d.rules.level.exact_rel * 100}% / ±{d.rules.level.imprecise_rel * 100}%).
        </p>
      </section>

      {points.length > 0 && (
        <section className="mt-4 rounded-lg border border-slate-200 bg-white p-4">
          <h2 className="mb-2 text-sm font-semibold">Sèrie oficial (darrers períodes)</h2>
          <table className="text-sm"><tbody>
            <tr>{points.map((p) => <th key={p.period} className={`px-3 py-1 text-xs font-normal ${p.period === det.official_period ? "bg-indigo-50 font-bold text-indigo-800" : "text-slate-500"}`}>{p.period}</th>)}</tr>
            <tr>{points.map((p) => <td key={p.period} className={`px-3 py-1 tabular-nums ${p.period === det.official_period ? "bg-indigo-50 font-bold" : ""}`}>{fmtNumber(p.value)}</td>)}</tr>
          </tbody></table>
          <p className="mt-1 text-xs text-slate-400">En blau, el període comparat amb l'afirmació.</p>
        </section>
      )}

      {(det.candidates ?? []).length > 0 && (
        <section className="mt-4 rounded-lg border border-slate-200 bg-white p-4">
          <h2 className="mb-2 text-sm font-semibold">Normes trobades</h2>
          <ul className="space-y-1 text-sm">
            {det.candidates!.map((c) => (
              <li key={c.identifier}><a className="text-indigo-700 underline" href={c.url} target="_blank" rel="noreferrer noopener">{c.source.toUpperCase()} {c.identifier} ↗</a> · {c.date} · {c.title}</li>
            ))}
          </ul>
        </section>
      )}

      <section className="mt-4 rounded-lg border border-slate-200 bg-white p-4 text-sm">
        <h2 className="mb-1 font-semibold">Context</h2>
        <p className="whitespace-pre-line text-slate-600">{d.segment_text}</p>
        <p className="mt-2 text-xs text-slate-400">Idioma detectat: {d.language ?? "—"} · origen: {d.source_type}</p>
      </section>
      <p className="mt-3 text-xs text-slate-500">{d.disclaimer}</p>
    </div>
  );
}

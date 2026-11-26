import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { api, type ExplainOut, type ExplainRow, type ExplainSort } from "../../shared/api/client";
import { signed } from "../../shared/format";
import { framingLabel, useFramingConfig } from "../../shared/hooks";
import { FramingLabel, MatchedTerms, MethodTag } from "../../shared/ui/Badges";

const SORTS: { id: ExplainSort; label: string; help: string }[] = [
  { id: "data", label: "Cronològic", help: "ordre neutre: del més antic al més recent (per defecte)" },
  { id: "carrega", label: "Càrrega del llenguatge", help: "puntuació del termòmetre de framing" },
  { id: "veus", label: "Veus citades", help: "nombre de fonts/actors amb veu al titular" },
  { id: "enfocament", label: "Enfocament", help: "agrupa per tipus d'enfocament" },
];

function Chips({ terms, tone }: { terms: string[]; tone: string }) {
  if (!terms.length) return null;
  return (
    <span className="mt-1 flex flex-wrap gap-1" data-testid="activated-terms">
      {terms.map((t) => (
        <span key={t} className={`rounded px-1.5 py-0.5 text-[10px] ${tone}`}>{t}</span>
      ))}
    </span>
  );
}

function Row({ r, labels, cfg }: { r: ExplainRow; labels: Record<string, string>; cfg: ReturnType<typeof useFramingConfig>["data"] }) {
  const c = r.classification;
  const a = r.analysis;
  const focusTerms = a.focus.matched[a.focus.primary] ?? [];
  return (
    <tr data-testid="explain-row" className="border-t border-slate-200 align-top">
      <td className="p-3">
        <div className="text-xs font-semibold text-slate-700">{r.outlet_name}</div>
        <a className="font-medium hover:underline" href={r.url} target="_blank" rel="noreferrer noopener">{r.title}</a>
      </td>
      {/* CAPA HUMANA: classificació del mitjà (YAML revisat), independent d'aquest text */}
      <td className="border-l-2 border-slate-300 bg-slate-50 p-3 tabular-nums" data-testid="col-human">{c.esquerra_dreta ? signed(c.esquerra_dreta.valor) : "—"}</td>
      <td className="bg-slate-50 p-3 tabular-nums">{c.nacional ? signed(c.nacional.valor) : "—"}</td>
      <td className="bg-slate-50 p-3 text-xs">
        <span className={`rounded px-1.5 py-0.5 font-semibold ${c.estat === "revisat" ? "bg-emerald-100 text-emerald-800" : "bg-amber-100 text-amber-800"}`}>{c.estat}</span>
        {c.revisor && <div className="mt-1 text-slate-500">per {c.revisor}</div>}
      </td>
      {/* CAPA AUTOMÀTICA: anàlisi d'aquest titular per regles */}
      <td className="border-l-2 border-indigo-300 bg-indigo-50/40 p-3" data-testid="col-text-load">
        {a.framing ? (
          <>
            <FramingLabel label={framingLabel(a.framing.score, cfg)} score={a.framing.score} />
            <div className="mt-1"><MatchedTerms f={a.framing} /></div>
          </>
        ) : <span className="text-slate-500">—</span>}
      </td>
      <td className="bg-indigo-50/40 p-3 text-xs" data-testid="col-text-voices">
        {a.voices.length ? <span>{a.voices.join(", ")}</span> : <span className="text-slate-500">cap font citada</span>}
      </td>
      <td className="bg-indigo-50/40 p-3 text-xs" data-testid="col-text-focus">
        <span className="rounded bg-indigo-100 px-1.5 py-0.5 font-semibold text-indigo-800">{a.focus.primary_label}</span>
        <span className="ml-1 text-slate-500" title="Etiqueta per regles: aproximada" aria-label="etiqueta aproximada, calculada per regles">≈</span>
        {a.focus.secondary.length > 0 && (
          <div className="mt-1 text-slate-500">també: {a.focus.secondary.map((s) => labels[s] ?? s).join(", ")}</div>
        )}
        <Chips terms={focusTerms} tone="bg-indigo-50 text-indigo-700" />
      </td>
    </tr>
  );
}

export function ExplainTable({ topicId }: { topicId: number }) {
  const [sort, setSort] = useState<ExplainSort>("data"); // per defecte neutre: cap mitjà surt «dalt» només per l'ordre inicial
  const [order, setOrder] = useState<"asc" | "desc">("asc");
  const cfg = useFramingConfig();
  const q = useQuery({
    queryKey: ["explain", topicId, sort, order],
    queryFn: () => api<ExplainOut>(`/api/topics/${topicId}/explicacio?sort=${sort}&order=${order}`),
  });

  return (
    <section className="mb-8 rounded-lg border border-slate-200 bg-white p-4" data-testid="explain-section">
      <div className="mb-1 flex items-center gap-2">
        <h2 className="font-semibold">Com s'explica</h2>
        <MethodTag provider="rules" />
      </div>
      <p className="mb-3 text-xs text-slate-500">
        Compara com cada mitjà exposa aquest mateix tema. Les dues capes van <strong>separades</strong>: a l'esquerra, la valoració
        humana del mitjà (no depèn d'aquest titular); a la dreta, l'anàlisi automàtica del text d'aquest titular.
      </p>

      <div className="mb-3 flex flex-wrap items-center gap-2 text-sm" role="group" aria-label="Ordena per">
        <span className="text-xs text-slate-500">Ordena per:</span>
        {SORTS.map((s) => (
          <button
            key={s.id}
            data-testid={`sort-${s.id}`}
            aria-pressed={sort === s.id}
            title={s.help}
            onClick={() => setSort(s.id)}
            className={`rounded border px-2 py-1 text-xs ${sort === s.id ? "border-slate-900 bg-slate-900 text-white" : "border-slate-300 text-slate-700 hover:bg-slate-50"}`}
          >
            {s.label}
          </button>
        ))}
        <button
          data-testid="sort-order"
          onClick={() => setOrder(order === "desc" ? "asc" : "desc")}
          className="rounded border border-slate-300 px-2 py-1 text-xs text-slate-700 hover:bg-slate-50"
        >
          {order === "desc" ? "↓ descendent" : "↑ ascendent"}
        </button>
      </div>

      {q.isLoading && <p role="status" className="text-sm text-slate-500">Carregant…</p>}
      {q.isError && <p className="text-sm text-red-700">No s'ha pogut carregar l'anàlisi.</p>}
      {q.data && (
        <>
          <p role="note" className="mb-3 rounded border border-amber-200 bg-amber-50 p-2 text-xs text-amber-900" data-testid="explain-notice">
            {q.data.notice}
          </p>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[56rem] text-left text-sm" data-testid="explain-table">
              <caption className="sr-only">
                Titulars del tema: classificació humana del mitjà a l'esquerra i anàlisi automàtica del text a la dreta
              </caption>
              <thead>
                <tr>
                  <th rowSpan={2} scope="col" className="p-3 align-bottom text-xs font-semibold uppercase text-slate-500">Mitjà i titular</th>
                  <th colSpan={3} scope="colgroup" className="border-l-2 border-slate-300 bg-slate-100 p-2 text-xs font-semibold uppercase text-slate-700">
                    Classificació del mitjà · valoració humana revisada
                  </th>
                  <th colSpan={3} scope="colgroup" className="border-l-2 border-indigo-300 bg-indigo-100 p-2 text-xs font-semibold uppercase text-indigo-900">
                    Anàlisi del text d'aquest titular · regles, sense IA generativa
                  </th>
                </tr>
                <tr className="text-xs text-slate-500">
                  <th scope="col" className="border-l-2 border-slate-300 bg-slate-100 p-2">Esquerra–dreta</th>
                  <th scope="col" className="bg-slate-100 p-2">Nacional</th>
                  <th scope="col" className="bg-slate-100 p-2">Estat</th>
                  <th scope="col" className="border-l-2 border-indigo-300 bg-indigo-100 p-2">Càrrega del llenguatge</th>
                  <th scope="col" className="bg-indigo-100 p-2">Veus citades</th>
                  <th scope="col" className="bg-indigo-100 p-2">Enfocament (aprox.)</th>
                </tr>
              </thead>
              <tbody>
                {q.data.rows.map((r) => <Row key={r.article_id} r={r} labels={q.data.focus_labels} cfg={cfg.data} />)}
              </tbody>
            </table>
          </div>

          <div className="mt-4 grid gap-4 text-sm md:grid-cols-2">
            <div>
              <h3 className="mb-1 text-xs font-semibold uppercase text-slate-500">Enfocaments al tema</h3>
              <ul className="space-y-0.5" data-testid="focus-distribution">
                {Object.entries(q.data.focus_distribution).sort((a, b) => b[1] - a[1]).map(([k, n]) => (
                  <li key={k}>{q.data.focus_labels[k] ?? k}: <strong>{n}</strong></li>
                ))}
              </ul>
            </div>
            <div>
              <h3 className="mb-1 text-xs font-semibold uppercase text-slate-500">Veus segons el nombre de mitjans que les citen</h3>
              {q.data.voices.length ? (
                <ul className="space-y-0.5" data-testid="voices-coverage">
                  {q.data.voices.slice(0, 8).map((v) => (
                    <li key={v.name}>
                      {v.name} <span className="text-slate-500">· {v.outlets.length === 1 ? `només ${v.outlets[0]}` : `${v.outlets.length} mitjans`}</span>
                    </li>
                  ))}
                </ul>
              ) : <p className="text-slate-500">Cap titular d'aquest tema cita fonts explícites.</p>}
            </div>
          </div>

          <details className="mt-4 text-xs text-slate-600">
            <summary className="cursor-pointer font-semibold">Límits d'aquesta anàlisi</summary>
            <ul className="mt-2 list-inside list-disc space-y-0.5">
              {q.data.limits.map((l) => <li key={l}>{l}</li>)}
            </ul>
            <p className="mt-2">Documentació: <code>docs/ai-act/com-s-explica.md</code> · lèxic editable: <code>config/focus.yaml</code>.</p>
          </details>
        </>
      )}
    </section>
  );
}

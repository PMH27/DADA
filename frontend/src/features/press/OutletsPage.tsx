import { useQuery } from "@tanstack/react-query";
import { Fragment, useState } from "react";

import { apiUrl } from "../../shared/api/base";
import { api, type AutoClassification, type AutoClassificationList, type AxisValue, type Capabilities, type Outlet, type OutletProposal, type SourceHealth, type SpectrumAxes } from "../../shared/api/client";
import { authHeaders } from "../../shared/api/base";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { signed } from "../../shared/format";
import { ProposalPanel } from "./ProposalPanel";

/** Punt sobre una escala -3..+3 (esquerra/centralisme a l'esquerra, dreta/sobiranisme a la dreta). */
function AxisDot({ axis }: { axis?: AxisValue | null }) {
  if (!axis) return <span className="text-xs text-slate-400">no avaluat</span>;
  const pct = ((axis.valor + 3) / 6) * 100;
  return (
    <div className="flex items-center gap-2">
      <div className="relative h-1.5 w-28 rounded bg-slate-200">
        <div className="absolute left-1/2 top-[-3px] h-3 w-px bg-slate-400" />
        <div className="absolute top-[-4px] h-3.5 w-3.5 -translate-x-1/2 rounded-full bg-slate-900" style={{ left: `${pct}%` }} />
      </div>
      <span className="w-6 text-xs tabular-nums text-slate-600">{signed(axis.valor)}</span>
    </div>
  );
}

const FEED_STYLE: Record<SourceHealth["status"], string> = {
  ok: "bg-emerald-100 text-emerald-800",
  intermitent: "bg-amber-100 text-amber-800",
  caiguda: "bg-red-100 text-red-800",
  pendent: "bg-slate-100 text-slate-600",
  sense_feed: "bg-slate-100 text-slate-600",
};

/** Estat de la ingesta (live): si el feed respon, i des de quan falla. */
function FeedStatus({ health }: { health?: SourceHealth }) {
  if (!health) return <span className="text-xs text-slate-400">—</span>;
  const since = health.last_success_at ? new Date(health.last_success_at).toLocaleString("ca") : "mai";
  const title =
    health.status === "ok"
      ? `Última lectura correcta: ${since}`
      : health.status === "pendent"
        ? "Encara no s'ha intentat llegir"
        : health.status === "sense_feed"
          ? "Sense RSS: només es pot afegir amb la captura des del navegador"
        : `${health.consecutive_failures} errors seguits (${health.last_error ?? "error"}). Última lectura correcta: ${since}`;
  return (
    <span title={title} className={`rounded px-2 py-0.5 text-xs font-semibold ${FEED_STYLE[health.status]}`}>
      {health.status === "sense_feed" ? "sense feed" : health.status}
    </span>
  );
}

const SOURCE_NAMES: Record<string, string> = { audiencia: "audiència (CEO)", ia: "IA local (titulars)", wikidata: "Wikidata", lexic: "lèxic" };
const fmt = (v: number | null | undefined) => (v == null ? "—" : v > 0 ? `+${v}` : String(v));

/** Valor automàtic publicat sota el punt humà: és el que fan servir la cobertura i el Blindspot. */
function AutoChip({ a }: { a?: AutoClassification }) {
  if (!a || a.published_value == null) return null;
  return (
    <div className="mt-1 text-[10px] text-slate-500" title="Classificació automàtica publicada (és la que fa servir la cobertura)">
      auto <b className="text-slate-700">{fmt(a.published_value)}</b>{a.status === "retingut" && <span className="ml-1 rounded bg-amber-100 px-1 text-amber-800">avís</span>}
    </div>
  );
}

function AutoDetail({ items, canAccept, onAccept }: { items: (AutoClassification | undefined)[]; canAccept: boolean; onAccept: (axis: string) => void }) {
  const present = items.filter((a): a is AutoClassification => !!a);
  if (!present.length) return null;
  return (
    <div className="rounded-[12px] border border-sky-200 bg-sky-50/60 p-3 text-[13px]" data-testid="auto-classification">
      <div className="mb-1 font-semibold">Classificació automàtica</div>
      {present.map((a) => (
        <div key={a.axis} className="mb-1">
          <b>{a.axis === "esquerra_dreta" ? "Esquerra–dreta" : "Centralisme–sobiranisme"}:</b>{" "}
          publicat {fmt(a.published_value)} · calculat {fmt(a.computed_value)} · confiança {a.confidence}
          <span className="ml-1 text-xs text-slate-500">
            ({Object.entries(a.sources).map(([k, s]) => `${SOURCE_NAMES[k] ?? k} ${fmt(s.value)}`).join(", ") || "cap font"})
          </span>
          {a.alert && <div className="text-xs text-amber-800">{a.alert}</div>}
          {a.status === "retingut" && a.computed_value != null && canAccept && (
            <button type="button" className="mt-1 rounded bg-slate-900 px-2 py-0.5 text-xs font-semibold text-white" onClick={() => onAccept(a.axis)}>
              Confirma {fmt(a.computed_value)}
            </button>
          )}
        </div>
      ))}
      <p className="text-[11px] text-slate-500">Si no hi ha valor automàtic publicat, la cobertura fa servir el de la revisió humana.</p>
    </div>
  );
}

export function OutletsPage() {
  const outlets = useQuery({ queryKey: ["outlets"], queryFn: () => api<Outlet[]>("/api/outlets") });
  const axes = useQuery({ queryKey: ["axes"], queryFn: () => api<SpectrumAxes>("/api/spectrum/axes") });
  const sources = useQuery({ queryKey: ["sources-health"], queryFn: () => api<SourceHealth[]>("/api/sources/health") });
  const proposals = useQuery({ queryKey: ["outlet-proposals"], queryFn: () => api<OutletProposal[]>("/api/outlet-proposals"), staleTime: 10 * 60_000 });
  const proposalBySlug = new Map((proposals.data ?? []).map((p) => [p.slug, p]));
  const auto = useQuery({ queryKey: ["outlet-classification"], queryFn: () => api<AutoClassificationList>("/api/outlet-classification") });
  const autoBy = new Map((auto.data?.items ?? []).map((a) => [`${a.outlet_slug}|${a.axis}`, a]));
  const caps = useQuery({ queryKey: ["capabilities"], queryFn: () => api<Capabilities>("/api/system/capabilities"), retry: false });
  const qc = useQueryClient();
  const accept = useMutation({
    mutationFn: async ({ slug, axis }: { slug: string; axis: string }) => {
      const res = await fetch(apiUrl(`/api/admin/outlet-classification/${slug}/${axis}/accept`), { method: "POST", headers: authHeaders() });
      if (!res.ok) throw new Error(`No s'ha pogut confirmar (${res.status})`);
    },
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["outlet-classification"] }),
  });
  const healthBySlug = new Map((sources.data ?? []).map((h) => [h.outlet_slug, h]));
  const [open, setOpen] = useState<string | null>(null);
  const hasProvisional = (outlets.data ?? []).some((o) => o.status === "provisional");

  return (
    <div className="max-w-5xl">
      <h1 className="text-xl font-bold">Mitjans i metodologia</h1>

      <section className="my-4 rounded-lg border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900">
        <p className="font-semibold">{hasProvisional ? "Classificació provisional i auditable" : "Classificació revisada i auditable"}</p>
        <p className="mt-1">
          Els valors són avaluacions editorials revisables, no veritats. La cobertura i el Blindspot fan servir la <b>classificació
          automàtica</b> quan dues fonts independents o més hi coincideixen (audiència del CEO, IA local sobre titulars, Wikidata i lèxic);
          si no, el valor de la revisió humana (el punt de la taula). Un canvi d'un punt o més s'atura fins que algú el confirma.
          {hasProvisional
            ? <> Fins que cada valor tingui fonts verificables i un revisor, queda marcat com a <em>provisional</em>.</>
            : <> Cada valor ha estat revisat per una persona i cita la seva font; «revisat» no els converteix en fets: la propietat sense contrastar es marca «no verificat» i la fiabilitat factual encara no té cap valoració.</>}
        </p>
        <p className="mt-2">
          A cada mitjà hi ha també una <b>proposta automàtica</b> (Wikidata i expressions marcades als titulars, per regles i sense IA
          generativa): és un indici amb proves per ajudar la revisió, mai una classificació. Si s'allunya 2 punts o més del valor humà,
          surt «revisa-ho».{" "}
          <a className="font-semibold underline" href={apiUrl("/api/outlet-proposals/export?format=md")} download>Full de revisió (Markdown)</a>
          {" · "}
          <a className="font-semibold underline" href={apiUrl("/api/outlet-proposals/export?format=csv")} download>CSV</a>
        </p>
        {axes.data && (
          <ul className="mt-2 list-inside list-disc text-amber-800">
            {axes.data.criteris.map((c) => <li key={c}>{c}</li>)}
          </ul>
        )}
      </section>

      {outlets.isLoading && <p className="text-slate-500">Carregant…</p>}
      {outlets.isError && <p className="text-red-700">No s'ha pogut carregar el catàleg.</p>}

      {outlets.data && (
        <table className="w-full border-collapse rounded-lg border border-slate-200 bg-white text-sm">
          <thead className="bg-slate-100 text-left text-xs uppercase text-slate-500">
            <tr>
              <th className="p-3">Mitjà</th>
              <th className="p-3">Esquerra ↔ Dreta</th>
              <th className="p-3">Centralisme ↔ Sobiranisme</th>
              <th className="p-3">Propietat</th>
              <th className="p-3">Estat</th>
              <th className="p-3">Feed</th>
            </tr>
          </thead>
          <tbody>
            {outlets.data.map((o) => (
              <Fragment key={o.slug}>
                <tr className="cursor-pointer border-t border-slate-200 hover:bg-slate-50" onClick={() => setOpen(open === o.slug ? null : o.slug)}>
                  <td className="p-3 font-medium">{o.name} <span className="text-xs uppercase text-slate-400">{o.language}</span></td>
                  <td className="p-3"><AxisDot axis={o.spectrum.esquerra_dreta} /><AutoChip a={autoBy.get(`${o.slug}|esquerra_dreta`)} /></td>
                  <td className="p-3"><AxisDot axis={o.spectrum.nacional} /><AutoChip a={autoBy.get(`${o.slug}|nacional`)} /></td>
                  <td className="p-3 text-slate-600">
                    {o.ownership.grup ?? "—"}
                    {o.ownership.grup && !o.ownership.verificat && <span className="ml-1 text-xs text-slate-400">(no verificat)</span>}
                  </td>
                  <td className="p-3">
                    <span className={`rounded px-2 py-0.5 text-xs font-semibold ${o.status === "revisat" ? "bg-emerald-100 text-emerald-800" : "bg-amber-100 text-amber-800"}`}>
                      {o.status}
                    </span>
                  </td>
                  <td className="p-3">
                    <FeedStatus health={healthBySlug.get(o.slug)} />
                    {proposalBySlug.get(o.slug)?.axes.some((a) => a.differs) && (
                      <span className="ml-1 rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold text-amber-800" title="La proposta automàtica s'allunya del valor humà">revisa-ho</span>
                    )}
                  </td>
                </tr>
                {open === o.slug && (
                  <tr className="bg-slate-50">
                    <td colSpan={6} className="space-y-2 p-4 text-slate-700">
                      <p><strong>Esquerra–dreta:</strong> {o.spectrum.esquerra_dreta?.justificacio ?? "—"}</p>
                      <p><strong>Centralisme–sobiranisme:</strong> {o.spectrum.nacional?.justificacio ?? "—"}</p>
                      <p><strong>Fiabilitat:</strong> {o.spectrum.fiabilitat ? o.spectrum.fiabilitat.justificacio : "No avaluada (cal una font externa verificable)."}</p>
                      <AutoDetail items={[autoBy.get(`${o.slug}|esquerra_dreta`), autoBy.get(`${o.slug}|nacional`)]}
                        canAccept={!!caps.data?.admin || caps.data?.deployment === "local"} onAccept={(axis) => accept.mutate({ slug: o.slug, axis })} />
                      {proposalBySlug.get(o.slug) && <ProposalPanel p={proposalBySlug.get(o.slug)!} />}
                      <p className="text-xs text-slate-500">
                        {o.article_count} titulars · revisor: {o.reviewer ?? "cap"}
                        {o.homepage && <> · <a className="underline" href={o.homepage} target="_blank" rel="noreferrer noopener">web</a></>}
                      </p>
                    </td>
                  </tr>
                )}
              </Fragment>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

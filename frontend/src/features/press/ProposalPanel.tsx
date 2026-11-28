import type { OutletProposal } from "../../shared/api/client";

const AXIS: Record<string, [string, string, string]> = {
  esquerra_dreta: ["Esquerra–dreta", "esquerra", "dreta"],
  nacional: ["Centralisme–sobiranisme", "centralisme", "sobiranisme"],
};
const fmt = (v: number | null) => (v == null ? "—" : v > 0 ? `+${v}` : String(v));
const EXTERNAL = { target: "_blank", rel: "noreferrer noopener" } as const;

/** Proposta automàtica per a UN mitjà, amb les proves visibles. No canvia res: decideix una persona. */
export function ProposalPanel({ p }: { p: OutletProposal }) {
  return (
    <div className="rounded-[12px] border border-violet-200 bg-violet-50/60 p-3" data-testid="outlet-proposal">
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <span className="text-sm font-semibold">Proposta automàtica</span>
        <span className="rounded bg-violet-100 px-1.5 py-0.5 text-[10px] font-semibold text-violet-800">{p.notice}</span>
        <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] text-slate-600">per regles · sense IA generativa</span>
      </div>
      <div className="grid gap-3 md:grid-cols-2">
        {p.axes.map((a) => {
          const [name, neg, pos] = AXIS[a.axis];
          return (
            <div key={a.axis} className="rounded-[10px] bg-white p-3 text-[13px]">
              <div className="flex flex-wrap items-baseline gap-2">
                <b>{name}</b>
                <span>persona: <b>{fmt(a.human_value)}</b></span>
                <span>proposta: <b>{fmt(a.proposed_value)}</b></span>
                <span className="text-xs text-slate-500">confiança {a.confidence}</span>
                {a.differs && <span className="rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold text-amber-800">revisa-ho</span>}
              </div>
              {a.note && <p className="mt-1 text-xs text-amber-800">{a.note}</p>}
              <p className="mt-2 text-xs text-slate-600">
                <b>Wikidata:</b>{" "}
                {a.wikidata.matches.length
                  ? a.wikidata.matches.map((m) => `${m.label} (${fmt(m.valor)})`).join(", ")
                  : a.wikidata.note ?? "—"}
                {a.wikidata.url && <> · <a className="underline" href={a.wikidata.url} {...EXTERNAL}>{a.wikidata.qid} ↗</a></>}
              </p>
              <p className="mt-1 text-xs text-slate-600">
                <b>Titulars ({p.window_days} dies):</b> {a.text.hits} coincidències en {a.text.articles} titulars
                {a.text.value != null ? <> → {fmt(a.text.value)}</> : " (sense prou dades)"}
              </p>
              {a.text.evidence.length > 0 && (
                <ul className="mt-1 flex flex-wrap gap-1 text-[11px]">
                  {a.text.evidence.slice(0, 5).map((e) => (
                    <li key={e.term} title={e.why} className={`rounded px-1.5 py-0.5 ${e.side > 0 ? "bg-sky-100 text-sky-900" : "bg-rose-100 text-rose-900"}`}>
                      «{e.term}» ×{e.articles} · {e.side > 0 ? pos : neg}
                    </li>
                  ))}
                </ul>
              )}
              {a.text.examples.length > 0 && (
                <ul className="mt-1 space-y-0.5 text-[11px] text-slate-500">
                  {a.text.examples.map((x) => (
                    <li key={x.url}><a className="underline" href={x.url} {...EXTERNAL}>{x.title}</a> <span>(«{x.term}»)</span></li>
                  ))}
                </ul>
              )}
            </div>
          );
        })}
      </div>
      <p className="mt-2 text-xs text-slate-600">
        <b>Propietat segons Wikidata:</b> {p.ownership.owners.join(", ") || "—"}
        {p.ownership.matches === false && <span className="ml-1 rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold text-amber-800">no coincideix amb el catàleg</span>}
        {p.ownership.source_url && <> · <a className="underline" href={p.ownership.source_url} {...EXTERNAL}>font ↗</a></>}
      </p>
      <p className="mt-1 text-[11px] text-slate-500">{p.method}</p>
    </div>
  );
}

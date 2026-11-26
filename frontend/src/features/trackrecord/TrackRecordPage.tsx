import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";

import { api, type ActorSummary, type SearchHit } from "../../shared/api/client";
import { formatRelative } from "../../shared/format";
import { SyntheticTag } from "../../shared/ui/Badges";

/** Ressalta els termes trobats per FTS5 (marcats com [[terme]]) sense injectar HTML. */
export function Highlight({ text }: { text: string }) {
  const parts = text.split(/(\[\[.*?\]\])/g);
  return (
    <>
      {parts.map((p, i) =>
        p.startsWith("[[") ? <mark key={i} className="rounded bg-yellow-200 px-0.5">{p.slice(2, -2)}</mark> : <span key={i}>{p}</span>,
      )}
    </>
  );
}

export function TrackRecordPage() {
  const [q, setQ] = useState("");
  const actors = useQuery({ queryKey: ["actors"], queryFn: () => api<ActorSummary[]>("/api/actors") });
  const term = q.trim();
  const hits = useQuery({
    queryKey: ["search", term],
    queryFn: () => api<SearchHit[]>(`/api/statements/search?q=${encodeURIComponent(term)}`),
    enabled: term.length >= 2,
  });
  const pending = actors.data?.reduce((n, a) => n + a.pending, 0) ?? 0;

  return (
    <div className="max-w-4xl">
      <h1 className="text-xl font-bold">Hemeroteca</h1>
      <p className="mb-2 text-sm text-slate-600">
        Declaracions i votacions per actor públic, per detectar possibles contradiccions amb el que va dir o votar abans.
      </p>
      <p className="mb-4 rounded border border-violet-200 bg-violet-50 p-3 text-xs text-violet-900">
        <strong>Revisió humana obligatòria.</strong> DADA només marca parells <em>sospitosos</em> amb regles heurístiques (poden ser falsos
        positius). Mai afirma que algú s'ha contradit: cada cas queda «pendent de revisió humana» fins que una persona el confirma o el descarta.
        {pending > 0 && <> Ara n'hi ha <b>{pending}</b> pendents.</>}
      </p>

      <input
        aria-label="Cerca a les declaracions"
        className="mb-3 w-full rounded border border-slate-300 bg-white px-3 py-2 text-sm"
        placeholder="Cerca full-text a les declaracions i votacions (ex.: lloguers, finançament, atur)…"
        value={q}
        onChange={(e) => setQ(e.target.value)}
      />
      {term.length >= 2 && (
        <section className="mb-6 rounded-lg border border-slate-200 bg-white" aria-label="Resultats de la cerca">
          {hits.isLoading && <p className="p-4 text-slate-500">Cercant…</p>}
          {hits.data?.length === 0 && <p className="p-4 text-slate-500">Cap resultat per a «{term}».</p>}
          <ul className="divide-y divide-slate-100">
            {hits.data?.map((h) => (
              <li key={h.statement.id} className="p-3 text-sm">
                <Link className="font-semibold hover:underline" to={`/hemeroteca/${h.actor_slug}`}>{h.actor_name}</Link>
                <span className="ml-2 text-xs text-slate-400">{h.statement.kind === "vote" ? "votació" : "declaració"} · {formatRelative(h.statement.said_at)}</span>
                <p className="text-slate-700"><Highlight text={h.snippet} /></p>
              </li>
            ))}
          </ul>
        </section>
      )}

      <div className="grid gap-3 md:grid-cols-2">
        {actors.data?.map((a) => (
          <Link key={a.slug} to={`/hemeroteca/${a.slug}`} className="rounded-lg border border-slate-200 bg-white p-4 hover:border-slate-400">
            <div className="flex items-center gap-2">
              <h2 className="font-semibold">{a.name}</h2>
              {a.is_synthetic && <SyntheticTag />}
              {a.pending > 0 && <span className="ml-auto rounded bg-violet-100 px-2 py-0.5 text-xs font-semibold text-violet-800">{a.pending} pendent{a.pending > 1 ? "s" : ""}</span>}
            </div>
            <p className="text-sm text-slate-500">{[a.role, a.party].filter(Boolean).join(" · ")}</p>
            <p className="mt-2 text-xs text-slate-500">{a.statements} declaracions · {a.votes} votacions{a.confirmed > 0 && ` · ${a.confirmed} confirmada${a.confirmed > 1 ? "es" : ""}`}</p>
          </Link>
        ))}
      </div>
    </div>
  );
}

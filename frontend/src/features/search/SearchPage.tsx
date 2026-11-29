import { useQuery } from "@tanstack/react-query";
import { type FormEvent, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";

import { OutletRow } from "./OutletRow";
import { PositionMap } from "./PositionMap";
import { searchTopic } from "./searchApi";

const DAYS = [7, 30, 90];

/** Cercador (ADR 0018): com en parla cada mitjà, per angle i per posició aproximada als dos eixos. L'estat va a l'URL. */
export function SearchPage() {
  const [params, setParams] = useSearchParams();
  const q = params.get("q") ?? "";
  const days = Number(params.get("days") ?? 90) || 90;
  const drop = params.getAll("drop");
  const [draft, setDraft] = useState(q);
  useEffect(() => setDraft(q), [q]);

  const result = useQuery({
    queryKey: ["search", q, days, drop],
    queryFn: () => searchTopic(q, days, drop),
    enabled: q.trim().length >= 2,
    staleTime: 60_000,
  });

  function update(next: { q?: string; days?: number; drop?: string[] }) {
    const p = new URLSearchParams();
    p.set("q", (next.q ?? q).trim());
    p.set("days", String(next.days ?? days));
    for (const d of next.drop ?? drop) p.append("drop", d);
    setParams(p);
  }

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (draft.trim().length >= 2) update({ q: draft, drop: [] });
  }

  const data = result.data;
  const extra = data ? [...data.terms.ai, ...data.terms.synonyms.slice(0, 6)] : [];

  return (
    <div className="max-w-5xl">
      <h1 className="text-xl font-bold">Cercador</h1>
      <p className="mb-4 text-sm text-slate-600">Busca un tema i mira des de quin angle l'explica cada mitjà i on cau als eixos quan en parla.</p>

      <form onSubmit={onSubmit} className="mb-3 flex flex-wrap gap-2" role="search">
        <label htmlFor="search-q" className="sr-only">Tema</label>
        <input id="search-q" value={draft} onChange={(e) => setDraft(e.target.value)} maxLength={100} placeholder="habitatge, amnistia, aranzels…"
          className="min-w-0 flex-1 rounded-[12px] border border-slate-300 bg-white px-4 py-2.5 text-base" />
        <select aria-label="Període" value={days} onChange={(e) => update({ days: Number(e.target.value) })}
          className="rounded-[12px] border border-slate-300 bg-white px-3 py-2 text-sm">
          {DAYS.map((d) => <option key={d} value={d}>Últims {d} dies</option>)}
        </select>
        <button type="submit" className="rounded-[12px] bg-[var(--color-accent)] px-5 py-2.5 font-semibold text-white">Cerca</button>
      </form>

      {result.isFetching && <p className="text-slate-500">Cercant…</p>}
      {result.isError && <p className="text-red-700">No s'ha pogut fer la cerca. Torna-ho a provar d'aquí a una estona.</p>}

      {data && (
        <div className="space-y-4">
          <p role="note" className="rounded-[12px] bg-amber-50 px-3 py-2 text-xs text-amber-900">{data.notice}</p>
          {extra.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5 text-xs" data-testid="search-terms">
              <span className="text-slate-500">També he cercat:</span>
              {extra.map((t) => (
                <button key={t} type="button" onClick={() => update({ drop: [...drop, t] })} aria-label={`Treu «${t}» de la cerca`}
                  className="rounded-full bg-slate-100 px-2 py-0.5 hover:bg-slate-200">{t} ×</button>
              ))}
            </div>
          )}
          {data.outlets.length === 0 ? (
            <p className="rounded-[12px] border border-dashed border-slate-300 bg-white p-6 text-slate-500">
              Cap titular sobre aquest tema en els últims {data.days} dies.
            </p>
          ) : (
            <>
              <p className="text-sm text-slate-600">
                «{data.query}» · {data.total} titulars · {data.outlets.length} mitjans · últims {data.days} dies
                {data.pending > 0 && <> · {data.pending} pendents d'IA</>}
              </p>
              <PositionMap points={data.map} />
              <div className="space-y-2">{data.outlets.map((o) => <OutletRow key={o.slug} row={o} />)}</div>
            </>
          )}
        </div>
      )}
    </div>
  );
}

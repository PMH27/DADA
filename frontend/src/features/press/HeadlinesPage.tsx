import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { api, type ArticlePage, type Outlet } from "../../shared/api/client";
import { formatRelative } from "../../shared/format";

const PAGE = 30;

export function HeadlinesPage() {
  const [outlet, setOutlet] = useState("");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(0);

  const outlets = useQuery({ queryKey: ["outlets"], queryFn: () => api<Outlet[]>("/api/outlets") });
  const articles = useQuery({
    queryKey: ["articles", outlet, q, page],
    queryFn: () => {
      const p = new URLSearchParams({ limit: String(PAGE), offset: String(page * PAGE) });
      if (outlet) p.set("outlet", outlet);
      if (q.trim().length >= 2) p.set("q", q.trim());
      return api<ArticlePage>(`/api/articles?${p}`);
    },
  });

  const total = articles.data?.total ?? 0;

  return (
    <div className="max-w-4xl">
      <h1 className="text-xl font-bold">Titulars</h1>
      <p className="mb-4 text-sm text-slate-600">
        Només titular, entradeta i enllaç a l'original. DADA no emmagatzema el text complet de les notícies.
      </p>

      <div className="mb-4 flex gap-3">
        <select
          className="rounded border border-slate-300 bg-white px-3 py-2 text-sm"
          value={outlet}
          onChange={(e) => { setOutlet(e.target.value); setPage(0); }}
        >
          <option value="">Tots els mitjans</option>
          {outlets.data?.map((o) => (
            <option key={o.slug} value={o.slug}>{o.name}</option>
          ))}
        </select>
        <input
          className="flex-1 rounded border border-slate-300 bg-white px-3 py-2 text-sm"
          placeholder="Cerca en titulars i entradetes…"
          value={q}
          onChange={(e) => { setQ(e.target.value); setPage(0); }}
        />
      </div>

      {articles.isLoading && <p className="text-slate-500">Carregant…</p>}
      {articles.isError && <p className="text-red-700">No s'han pogut carregar els titulars.</p>}

      <ul className="divide-y divide-slate-200 rounded-lg border border-slate-200 bg-white">
        {articles.data?.items.map((a) => (
          <li key={a.id} className="p-4">
            <div className="mb-1 flex items-center gap-2 text-xs text-slate-500">
              <span className="font-semibold text-slate-700">{a.outlet_name}</span>
              <span>·</span>
              <span>{formatRelative(a.published_at)}</span>
              {a.is_synthetic && (
                <span className="rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold uppercase text-amber-800">
                  sintètic
                </span>
              )}
            </div>
            {a.is_synthetic ? (
              <div className="font-medium">{a.title}</div>
            ) : (
              <a className="font-medium hover:underline" href={a.url} target="_blank" rel="noreferrer noopener">
                {a.title}
              </a>
            )}
            {a.summary && <p className="mt-1 text-sm text-slate-600">{a.summary}</p>}
          </li>
        ))}
        {articles.data && articles.data.items.length === 0 && (
          <li className="p-6 text-center text-slate-500">Cap titular amb aquests filtres.</li>
        )}
      </ul>

      <div className="mt-4 flex items-center justify-between text-sm text-slate-600">
        <span>{total} titulars</span>
        <div className="flex gap-2">
          <button className="rounded border px-3 py-1 disabled:opacity-40" disabled={page === 0} onClick={() => setPage(page - 1)}>
            Anterior
          </button>
          <button className="rounded border px-3 py-1 disabled:opacity-40" disabled={(page + 1) * PAGE >= total} onClick={() => setPage(page + 1)}>
            Següent
          </button>
        </div>
      </div>
    </div>
  );
}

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

      <div className="mb-4 flex flex-col gap-2 sm:flex-row sm:gap-3">
        <select
          className="rounded-[10px] border-0 bg-slate-100 px-3 py-2 text-sm"
          value={outlet}
          onChange={(e) => { setOutlet(e.target.value); setPage(0); }}
        >
          <option value="">Tots els mitjans</option>
          {outlets.data?.map((o) => (
            <option key={o.slug} value={o.slug}>{o.name}</option>
          ))}
        </select>
        <input
          type="search"
          className="flex-1 rounded-[10px] border-0 bg-slate-100 px-3 py-2 text-sm placeholder:text-slate-500"
          placeholder="Cerca en titulars i entradetes…"
          value={q}
          onChange={(e) => { setQ(e.target.value); setPage(0); }}
        />
      </div>

      {articles.isLoading && <p className="text-slate-500">Carregant…</p>}
      {articles.isError && <p className="text-red-700">No s'han pogut carregar els titulars.</p>}

      <ul className="divide-y divide-slate-200 overflow-hidden rounded-[14px] bg-white shadow-[var(--shadow-card)]">
        {articles.data?.items.map((a) => (
          <li key={a.id} className="flex gap-3 px-4 py-3.5">
            <span aria-hidden="true" className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-slate-100 text-[13px] font-semibold text-slate-600">
              {a.outlet_name.replace(/^(El|La|Les|Els|L')\s*/i, "").slice(0, 2)}
            </span>
            <div className="min-w-0 flex-1">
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
              <div className="text-[16px] font-semibold leading-snug">{a.title}</div>
            ) : (
              <a className="text-[16px] font-semibold leading-snug hover:text-[var(--color-accent)]" href={a.url} target="_blank" rel="noreferrer noopener">
                {a.title}
              </a>
            )}
            {a.summary && <p className="mt-1 line-clamp-3 text-sm text-slate-600">{a.summary}</p>}
            </div>
          </li>
        ))}
        {articles.data && articles.data.items.length === 0 && (
          <li className="p-6 text-center text-slate-500">Cap titular amb aquests filtres.</li>
        )}
      </ul>

      <div className="mt-4 flex items-center justify-between text-sm text-slate-600">
        <span>{total} titulars</span>
        <div className="flex gap-2">
          <button className="rounded-full bg-slate-100 px-4 py-1.5 font-medium text-[var(--color-accent)] disabled:opacity-40" disabled={page === 0} onClick={() => setPage(page - 1)}>
            Anterior
          </button>
          <button className="rounded-full bg-slate-100 px-4 py-1.5 font-medium text-[var(--color-accent)] disabled:opacity-40" disabled={(page + 1) * PAGE >= total} onClick={() => setPage(page + 1)}>
            Següent
          </button>
        </div>
      </div>
    </div>
  );
}

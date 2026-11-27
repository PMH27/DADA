import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";

import { api, type ActorDetail, type ContradictionOut, type StatementOut } from "../../shared/api/client";
import { MethodTag, SyntheticTag } from "../../shared/ui/Badges";

const VOTE_LABEL: Record<string, string> = { a_favor: "A favor", en_contra: "En contra", abstencio: "Abstenció" };
const STATUS_STYLE: Record<string, string> = {
  pendent_revisio: "bg-violet-100 text-violet-800",
  confirmada: "bg-red-100 text-red-800",
  descartada: "bg-slate-200 text-slate-600",
};
const STATUS_LABEL: Record<string, string> = {
  pendent_revisio: "possible contradicció · pendent de revisió humana",
  confirmada: "confirmada per una persona",
  descartada: "descartada per una persona",
};
const fmtDate = (iso: string) => new Date(iso).toLocaleDateString("ca-ES", { day: "numeric", month: "long", year: "numeric" });

function StatementBox({ s, label }: { s: StatementOut; label: string }) {
  return (
    <div className="flex-1 rounded bg-slate-50 p-3 text-sm">
      <div className="mb-1 text-[11px] font-semibold uppercase text-slate-500">
        {label} · {fmtDate(s.said_at)} · {s.kind === "vote" ? `votació${s.vote ? ` (${VOTE_LABEL[s.vote] ?? s.vote})` : ""}` : "declaració"}
      </div>
      <p>«{s.text}»</p>
    </div>
  );
}

function ContradictionCard({ c, onReview, busy }: { c: ContradictionOut; onReview: (id: number, status: string, note: string) => void; busy: boolean }) {
  const [note, setNote] = useState(c.note ?? "");
  return (
    <article className="rounded-lg border border-slate-200 bg-white p-4" data-testid="contradiction">
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <span className={`rounded px-2 py-0.5 text-xs font-semibold ${STATUS_STYLE[c.status]}`}>{STATUS_LABEL[c.status]}</span>
        <span className="text-xs text-slate-500">similitud temàtica {Math.round(c.topic_overlap * 100)}% · confiança {Math.round(c.confidence * 100)}%</span>
        <span className="ml-auto"><MethodTag provider={c.engine === "llm" ? "llm" : "rules"} /></span>
      </div>
      <div className="flex flex-col gap-3 md:flex-row">
        <StatementBox s={c.earlier} label="Abans" />
        <StatementBox s={c.later} label="Després" />
      </div>
      <p className="mt-2 text-[11px] text-slate-400">{c.notice}</p>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <input aria-label="Nota de revisió" className="min-w-0 flex-1 rounded border border-slate-300 px-2 py-1 text-sm" placeholder="Nota de la revisió (opcional)" value={note} onChange={(e) => setNote(e.target.value)} />
        <button disabled={busy} className="rounded bg-red-700 px-3 py-1 text-sm font-semibold text-white disabled:opacity-40" onClick={() => onReview(c.id, "confirmada", note)}>Confirmar</button>
        <button disabled={busy} className="rounded bg-slate-600 px-3 py-1 text-sm font-semibold text-white disabled:opacity-40" onClick={() => onReview(c.id, "descartada", note)}>Descartar</button>
        {c.status !== "pendent_revisio" && (
          <button disabled={busy} className="rounded border border-slate-300 px-3 py-1 text-sm disabled:opacity-40" onClick={() => onReview(c.id, "pendent_revisio", note)}>Tornar a pendent</button>
        )}
      </div>
      {c.reviewer && c.reviewed_at && <p className="mt-2 text-xs text-slate-500">Revisat per {c.reviewer} el {fmtDate(c.reviewed_at)}.</p>}
    </article>
  );
}

export function ActorPage() {
  const { slug } = useParams();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["actor", slug], queryFn: () => api<ActorDetail>(`/api/actors/${slug}`), retry: false });
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["actor", slug] });
    qc.invalidateQueries({ queryKey: ["actors"] });
  };
  const review = useMutation({
    mutationFn: (v: { id: number; status: string; note: string }) =>
      api(`/api/contradictions/${v.id}`, {
        method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ status: v.status, note: v.note || null }),
      }),
    onSuccess: refresh,
  });
  const detect = useMutation({ mutationFn: () => api<{ new: number }>(`/api/trackrecord/detect?actor=${slug}`, { method: "POST" }), onSuccess: refresh });

  if (q.isLoading) return <p className="text-slate-500">Carregant…</p>;
  if (q.isError || !q.data) return <div><p className="text-red-700">Actor no trobat.</p><Link className="underline" to="/hemeroteca">Tornar</Link></div>;
  const { actor, timeline, contradictions } = q.data;

  return (
    <div className="max-w-4xl">
      <Link className="text-sm text-slate-500 hover:underline" to="/hemeroteca">← Hemeroteca</Link>
      <div className="mb-1 mt-2 flex items-center gap-2">
        <h1 className="text-xl font-bold">{actor.name}</h1>
        {actor.is_synthetic && <SyntheticTag />}
      </div>
      <p className="mb-4 text-sm text-slate-500">{[actor.role, actor.party].filter(Boolean).join(" · ")}</p>

      <section className="mb-8">
        <div className="mb-2 flex items-center gap-3">
          <h2 className="font-semibold">Possibles contradiccions ({contradictions.length})</h2>
          <button className="ml-auto rounded border border-slate-300 px-3 py-1 text-sm disabled:opacity-40" disabled={detect.isPending} onClick={() => detect.mutate()}>
            {detect.isPending ? "Cercant…" : "Tornar a detectar"}
          </button>
        </div>
        {detect.data && <p className="mb-2 text-xs text-slate-500">{detect.data.new} nous parells marcats per revisar.</p>}
        {(detect.isError || review.isError) && (
          <p role="alert" className="mb-2 text-xs text-red-700">
            Aquesta acció és només per a l'administració: introdueix el token d'administració (a dalt a la dreta) i torna-ho a provar.
          </p>
        )}
        <div className="space-y-3">
          {contradictions.map((c) => (
            <ContradictionCard key={c.id} c={c} busy={review.isPending} onReview={(id, status, note) => review.mutate({ id, status, note })} />
          ))}
          {contradictions.length === 0 && <p className="rounded border border-dashed border-slate-300 bg-white p-4 text-slate-500">Cap parell sospitós.</p>}
        </div>
      </section>

      <section>
        <h2 className="mb-2 font-semibold">Cronologia</h2>
        <ol className="space-y-2 border-l-2 border-slate-200 pl-4">
          {timeline.map((s) => (
            <li key={s.id} className="relative text-sm" data-testid="timeline-item">
              <span className={`absolute -left-[22px] top-1.5 h-2.5 w-2.5 rounded-full ${s.kind === "vote" ? "bg-indigo-600" : "bg-slate-400"}`} />
              <div className="text-xs text-slate-500">
                {fmtDate(s.said_at)} · {s.kind === "vote" ? `votació (${VOTE_LABEL[s.vote ?? ""] ?? s.vote})` : "declaració"}{s.topic && ` · ${s.topic}`}
              </div>
              <p>{s.text}</p>
            </li>
          ))}
        </ol>
      </section>
    </div>
  );
}

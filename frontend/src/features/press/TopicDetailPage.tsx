import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";

import { AXIS_LABEL, api, ApiError, type TopicDetail } from "../../shared/api/client";
import { formatRelative } from "../../shared/format";
import { framingLabel, useFramingConfig } from "../../shared/hooks";
import { capitalize, FramingLabel, MatchedTerms, MethodTag, SyntheticTag } from "../../shared/ui/Badges";
import { CoverageBars } from "../../shared/ui/CoverageBars";
import { FramingChart } from "../../shared/ui/FramingChart";
import { ExplainTable } from "./ExplainTable";

export function TopicDetailPage() {
  const { id } = useParams();
  const topic = useQuery({
    queryKey: ["topic", id],
    queryFn: () => api<TopicDetail>(`/api/topics/${id}`),
    retry: false,
  });
  const cfg = useFramingConfig();

  if (topic.isLoading) return <p className="text-slate-500">Carregant…</p>;
  if (topic.isError || !topic.data) {
    const notFound = topic.error instanceof ApiError && topic.error.status === 404;
    return (
      <div>
        <p className="text-red-700">{notFound ? "Aquest tema no existeix o ha sortit de la finestra de 72 h." : "No s'ha pogut carregar el tema."}</p>
        <Link className="underline" to="/temes">Tornar als temes</Link>
      </div>
    );
  }
  const t = topic.data;

  return (
    <div className="max-w-5xl">
      <Link className="text-sm text-slate-500 hover:underline" to="/temes">← Temes</Link>
      <div className="mb-1 mt-2 flex flex-wrap items-center gap-2">
        <h1 className="text-xl font-bold">{capitalize(t.label)}</h1>
        {t.has_synthetic && <SyntheticTag />}
        {t.blindspots.map((b) => (
          <span key={b.axis} className="rounded bg-red-100 px-2 py-0.5 text-xs font-semibold text-red-800">
            Punt cec · {AXIS_LABEL[b.axis]}
          </span>
        ))}
      </div>
      <p className="mb-6 text-sm text-slate-500">
        {t.article_count} titulars · {t.outlet_count} mitjans · primer {formatRelative(t.first_at)}
      </p>

      <section className="mb-8 rounded-lg border border-slate-200 bg-white p-4">
        <h2 className="mb-3 font-semibold">Cobertura per eix</h2>
        <CoverageBars coverage={t.coverage} blindspots={t.blindspots} />
        <p className="mt-3 text-xs text-slate-500">Passa el cursor per sobre d'una barra per veure quins mitjans ho cobreixen i quins no.</p>
      </section>

      <section className="mb-8 rounded-lg border border-slate-200 bg-white p-4">
        <div className="mb-1 flex items-center gap-2">
          <h2 className="font-semibold">Termòmetre de framing per mitjà</h2>
          <MethodTag provider={t.articles[0]?.framing?.provider ?? "rules"} />
        </div>
        <p className="mb-3 text-xs text-slate-500">
          Puntuació 0–100 del to del titular: clickbait + càrrega valorativa + lèxic emocional/alarmista. Només mesura el
          llenguatge del titular, no si la notícia és certa.
        </p>
        {cfg.data && (
          <FramingChart
            config={cfg.data}
            rows={t.outlet_framing.map((o) => ({
              name: o.outlet_name, clickbait: o.clickbait, evaluative: o.evaluative, emotional: o.emotional, score: o.score,
            }))}
          />
        )}
        <h3 className="mb-2 mt-4 text-sm font-semibold">A qui es dona veu</h3>
        <ul className="grid gap-x-6 gap-y-1 text-sm md:grid-cols-2">
          {t.outlet_framing.map((o) => (
            <li key={o.outlet_slug} className="flex gap-2">
              <span className="w-40 shrink-0 text-slate-600">{o.outlet_name}</span>
              <span className={o.quoted_actors.length ? "" : "text-slate-400"}>
                {o.quoted_actors.length ? o.quoted_actors.join(", ") : "cap font citada"}
              </span>
            </li>
          ))}
        </ul>
      </section>

      <ExplainTable topicId={t.id} />

      <section>
        <h2 className="mb-3 font-semibold">Titulars</h2>
        <ul className="divide-y divide-slate-200 rounded-lg border border-slate-200 bg-white">
          {t.articles.map((a) => (
            <li key={a.id} className="p-4">
              <div className="mb-1 flex flex-wrap items-center gap-2 text-xs text-slate-500">
                <span className="font-semibold text-slate-700">{a.outlet_name}</span>
                <span>{formatRelative(a.published_at)}</span>
                {a.is_synthetic && <SyntheticTag />}
                {a.framing && <FramingLabel label={framingLabel(a.framing.score, cfg.data)} score={a.framing.score} />}
              </div>
              {a.is_synthetic ? (
                <div className="font-medium">{a.title}</div>
              ) : (
                <a className="font-medium hover:underline" href={a.url} target="_blank" rel="noreferrer noopener">{a.title}</a>
              )}
              {a.framing && <div className="mt-1"><MatchedTerms f={a.framing} /></div>}
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}

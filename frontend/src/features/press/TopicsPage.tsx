import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";

import { api, type TopicSummary } from "../../shared/api/client";
import { formatRelative } from "../../shared/format";
import { framingLabel, useFramingConfig } from "../../shared/hooks";
import { capitalize, FramingLabel, SyntheticTag } from "../../shared/ui/Badges";
import { CoverageBars } from "../../shared/ui/CoverageBars";

export function TopicsPage() {
  const topics = useQuery({ queryKey: ["topics"], queryFn: () => api<TopicSummary[]>("/api/topics") });
  const framingCfg = useFramingConfig();

  return (
    <div className="max-w-4xl">
      <h1 className="text-xl font-bold">Temes</h1>
      <p className="mb-4 text-sm text-slate-600">
        Notícies agrupades per tema (TF-IDF, finestra de 72 h) i la cobertura de cada tema per banda de l'espectre:
        el % dels mitjans de la banda —amb titulars a la finestra— que l'han cobert. Els temes cobreixen almenys 2 mitjans.
      </p>

      {topics.isLoading && <p className="text-slate-500">Carregant…</p>}
      {topics.isError && <p className="text-red-700">No s'han pogut carregar els temes.</p>}
      {topics.data?.length === 0 && (
        <p className="rounded border border-dashed border-slate-300 bg-white p-6 text-slate-500">
          Encara no hi ha temes. Ingereix titulars (mode live) o carrega la demo.
        </p>
      )}

      <div className="space-y-3">
        {topics.data?.map((t) => (
          <Link
            key={t.id}
            to={`/temes/${t.id}`}
            className="block rounded-lg border border-slate-200 bg-white p-4 transition hover:border-slate-400"
          >
            <div className="mb-3 flex flex-wrap items-center gap-2">
              <h2 className="text-base font-semibold">{capitalize(t.label)}</h2>
              {t.has_synthetic && <SyntheticTag />}
              {t.blindspots.length > 0 && (
                <span className="rounded bg-red-100 px-2 py-0.5 text-xs font-semibold text-red-800">
                  Punt cec{t.blindspots.length > 1 ? " ×" + t.blindspots.length : ""}
                </span>
              )}
              {t.avg_framing != null && (
                <span className="ml-auto">
                  <FramingLabel label={framingLabel(t.avg_framing, framingCfg.data)} score={t.avg_framing} />
                </span>
              )}
            </div>
            <div className="mb-3 text-xs text-slate-500">
              {t.article_count} titulars · {t.outlet_count} mitjans · darrer {formatRelative(t.last_at)}
            </div>
            <CoverageBars coverage={t.coverage} blindspots={t.blindspots} compact />
          </Link>
        ))}
      </div>
    </div>
  );
}

import { useQuery } from "@tanstack/react-query";

import { api, type Health, type OutletFraming } from "../../shared/api/client";
import { useFramingConfig } from "../../shared/hooks";
import { FramingLabel, MethodTag } from "../../shared/ui/Badges";
import { FramingChart } from "../../shared/ui/FramingChart";

export function FramingPage() {
  const rows = useQuery({ queryKey: ["framing-outlets"], queryFn: () => api<OutletFraming[]>("/api/framing/outlets") });
  const cfg = useFramingConfig();
  const health = useQuery({ queryKey: ["health"], queryFn: () => api<Health>("/api/health") });

  return (
    <div className="max-w-5xl">
      <div className="mb-1 flex items-center gap-2">
        <h1 className="text-xl font-bold">Termòmetre de framing</h1>
        <MethodTag provider="rules" />
      </div>
      <p className="mb-4 text-sm text-slate-600">
        Mitjana per mitjà (finestra de 72 h) de la càrrega del llenguatge dels titulars. No mesura si una notícia és certa
        ni la qualitat del mitjà: només el to.
      </p>

      {health.data?.mode === "demo" && (
        <p className="mb-4 rounded border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
          <strong>Dades sintètiques:</strong> els titulars de la demo estan escrits per provar l'eina. Aquestes puntuacions NO
          reflecteixen el to real dels mitjans que hi apareixen.
        </p>
      )}

      {cfg.data && (
        <section className="mb-6 rounded-lg border border-slate-200 bg-white p-4 text-sm">
          <h2 className="mb-2 font-semibold">Com es calcula</h2>
          <p className="text-slate-600">
            Puntuació = {Math.round(cfg.data.weights.clickbait * 100)}% <span className="text-amber-600">clickbait</span> (patrons cridaners, !, ?, MAJÚSCULES) +{" "}
            {Math.round(cfg.data.weights.evaluative * 100)}% <span className="text-violet-600">adjectius valoratius</span> +{" "}
            {Math.round(cfg.data.weights.emotional * 100)}% <span className="text-red-600">lèxic emocional/alarmista</span>.
            Franges: {cfg.data.bands.map(([u, l], i) => `${l} (< ${i === cfg.data.bands.length - 1 ? 100 : u})`).join(" · ")}.
            Els lèxics i pesos són oberts i editables (<code>config/framing.yaml</code>); és una mesura aproximada basada en llistes
            de paraules, que pot errar amb ironia, cites o contextos.
          </p>
        </section>
      )}

      {rows.isLoading && <p className="text-slate-500">Carregant…</p>}
      {rows.isError && <p className="text-red-700">No s'ha pogut carregar el framing.</p>}

      {cfg.data && rows.data && (
        <section className="mb-8 rounded-lg border border-slate-200 bg-white p-4">
          <FramingChart
            config={cfg.data}
            rows={rows.data.map((r) => ({
              name: r.outlet_name, clickbait: r.clickbait, evaluative: r.evaluative, emotional: r.emotional, score: r.avg_score,
            }))}
          />
        </section>
      )}

      {rows.data && (
        <table className="w-full border-collapse rounded-lg border border-slate-200 bg-white text-sm">
          <thead className="bg-slate-100 text-left text-xs uppercase text-slate-500">
            <tr>
              <th className="p-3">Mitjà</th>
              <th className="p-3">Titulars</th>
              <th className="p-3">Framing mitjà</th>
              <th className="p-3">Cites</th>
              <th className="p-3">A qui dona més veu</th>
            </tr>
          </thead>
          <tbody>
            {rows.data.map((r) => (
              <tr key={r.outlet_slug} className="border-t border-slate-200">
                <td className="p-3 font-medium">{r.outlet_name}</td>
                <td className="p-3 tabular-nums text-slate-600">{r.articles}</td>
                <td className="p-3"><FramingLabel label={r.label} score={r.avg_score} /></td>
                <td className="p-3 tabular-nums text-slate-600">{r.quote_count}</td>
                <td className="p-3 text-slate-600">
                  {r.top_actors.length ? r.top_actors.map((a) => `${a.name} (${a.count})`).join(", ") : <span className="text-slate-400">—</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

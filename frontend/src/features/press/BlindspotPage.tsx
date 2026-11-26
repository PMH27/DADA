import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";

import { AXIS_LABEL, api, type BlindspotAlert, type BlindspotSide } from "../../shared/api/client";
import { capitalize, SyntheticTag } from "../../shared/ui/Badges";

function Side({ title, side, tone }: { title: string; side: BlindspotSide; tone: string }) {
  const pct = Math.round(side.pct * 100);
  return (
    <div className="flex-1">
      <div className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">{title}</div>
      <div className="mb-1 text-sm font-medium">{side.label}</div>
      <div className="h-3 rounded bg-slate-100">
        <div className={`h-3 rounded ${tone}`} style={{ width: `${pct}%` }} />
      </div>
      <div className="mt-1 text-xs tabular-nums text-slate-600">{pct}% · {side.covering} de {side.total} mitjans</div>
    </div>
  );
}

export function BlindspotPage() {
  const alerts = useQuery({ queryKey: ["blindspots"], queryFn: () => api<BlindspotAlert[]>("/api/blindspots") });

  return (
    <div className="max-w-4xl">
      <h1 className="text-xl font-bold">Blindspot Radar</h1>
      <p className="mb-2 text-sm text-slate-600">
        Temes amb gran cobertura en un extrem de l'espectre i ignorats per l'altre. Alerta quan una banda en cobreix ≥ 70 %
        i l'altra ≤ 15 % (configurable a <code>config/blindspot.yaml</code>), amb almenys 4 titulars i 3 mitjans.
      </p>
      <p className="mb-4 rounded border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
        <strong>Compte:</strong> DADA només veu els titulars dels feeds RSS. Que un mitjà no aparegui no vol dir que no hagi
        cobert el tema (pot haver-lo publicat fora de la portada o del feed). Els mitjans sense cap titular a la finestra no
        compten com a «ignorants». Són pistes per investigar, no conclusions.
      </p>

      {alerts.isLoading && <p className="text-slate-500">Carregant…</p>}
      {alerts.isError && <p className="text-red-700">No s'han pogut carregar les alertes.</p>}
      {alerts.data?.length === 0 && (
        <p className="rounded border border-dashed border-slate-300 bg-white p-6 text-slate-500">Cap punt cec amb els llindars actuals.</p>
      )}

      <div className="space-y-4">
        {alerts.data?.map((a) => (
          <article key={`${a.topic_id}-${a.axis}`} className="rounded-lg border border-slate-200 bg-white p-4">
            <div className="mb-3 flex flex-wrap items-center gap-2">
              <Link className="text-base font-semibold hover:underline" to={`/temes/${a.topic_id}`}>
                {capitalize(a.topic_label)}
              </Link>
              {a.has_synthetic && <SyntheticTag />}
              <span className="rounded bg-slate-100 px-2 py-0.5 text-xs text-slate-600">{AXIS_LABEL[a.axis] ?? a.axis}</span>
              <span className="ml-auto text-xs text-slate-500">
                {a.article_count} titulars · {a.outlet_count} mitjans · diferència {Math.round(a.severity * 100)} punts
              </span>
            </div>
            <div className="flex gap-6">
              <Side title="Ho cobreix" side={a.covering} tone="bg-indigo-600" />
              <Side title="Ho ignora" side={a.ignoring} tone="bg-slate-400" />
            </div>
            <div className="mt-3 grid gap-3 text-xs text-slate-600 md:grid-cols-2">
              <p><strong>Cobreixen:</strong> {a.covering_outlets.join(", ") || "—"}</p>
              <p><strong>No hi surten:</strong> {a.ignoring_outlets.join(", ") || "—"}</p>
            </div>
          </article>
        ))}
      </div>
    </div>
  );
}

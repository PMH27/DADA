import type { SearchAxis, SearchOutlet } from "../../shared/api/client";
import { safeHttpUrl } from "../validator/validatorApi";
import { angleStyle } from "./angleStyle";

const sign = (v: number | null) => (v === null ? "—" : v > 0 ? `+${v}` : String(v));

function Axis({ name, axis }: { name: string; axis: SearchAxis }) {
  return (
    <span>
      {name} <strong>{axis.value === null ? "—" : sign(axis.value)}</strong>
      <span className="text-slate-500"> ({axis.note ?? `${axis.n} titulars`})</span>
    </span>
  );
}

/** Una fila per mitjà: angles en %, posició aproximada als eixos, la classificació general a part i els titulars com a prova. */
export function OutletRow({ row }: { row: SearchOutlet }) {
  return (
    <details className="rounded-[14px] bg-white p-3" data-testid="search-outlet">
      <summary className="cursor-pointer list-none">
        <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
          <span className="font-semibold">{row.name}</span>
          <span className="text-xs text-slate-500">{row.n} {row.n === 1 ? "titular" : "titulars"}</span>
          <span className="flex flex-wrap gap-1">
            {row.angles.slice(0, 3).map((a) => (
              <span key={a.angle} className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${angleStyle(a.angle).className}`}>
                {a.label} {Math.round(a.pct)} %
              </span>
            ))}
          </span>
        </div>
        <div className="mt-1 flex flex-wrap gap-x-4 text-xs">
          <Axis name="Esquerra–dreta" axis={row.axes.esquerra_dreta} />
          <Axis name="Nacional" axis={row.axes.nacional} />
          {row.pending > 0 && <span className="text-slate-500">IA pendent: {row.pending}</span>}
        </div>
        <div className="mt-0.5 text-[11px] text-slate-500">
          Classificació general del mitjà: {sign(row.general.esquerra_dreta)} · {sign(row.general.nacional)}
        </div>
      </summary>
      <ul className="mt-2 space-y-2 border-t border-slate-100 pt-2 text-sm">
        {row.headlines.map((h) => {
          const href = safeHttpUrl(h.url);
          return (
            <li key={h.article_id} data-testid="search-headline">
              {href ? <a href={href} target="_blank" rel="noreferrer noopener" className="font-medium hover:underline">{h.title}</a> : <span className="font-medium">{h.title}</span>}
              <div className="mt-0.5 flex flex-wrap gap-x-3 text-xs text-slate-600">
                <span>{h.angles.map((a) => angleStyle(a).label).join(" · ")}</span>
                <span>E–D {sign(h.esquerra_dreta)} · Nac {sign(h.nacional)}</span>
                <span>{new Date(h.published_at).toLocaleDateString("ca-ES")}</span>
                <span className="text-slate-400">{h.engine === "rules" ? "IA pendent" : h.ai_assisted ? "assistit per IA" : "dades de demostració"}</span>
              </div>
              {h.evidence && <blockquote className="mt-0.5 border-l-2 border-slate-300 pl-2 text-xs italic text-slate-600">«{h.evidence}»</blockquote>}
            </li>
          );
        })}
      </ul>
    </details>
  );
}

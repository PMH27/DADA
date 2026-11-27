import { Link } from "react-router-dom";

import { withKey } from "../api/base";
import type { ClaimReport, VerdictLabel } from "../api/client";
import { MethodTag } from "./Badges";

export const VERDICT_STYLE: Record<VerdictLabel, { badge: string; bar: string }> = {
  Verdader: { badge: "bg-emerald-100 text-emerald-800", bar: "border-l-emerald-500" },
  "Enganyós": { badge: "bg-red-100 text-red-800", bar: "border-l-red-500" },
  "Falta context": { badge: "bg-amber-100 text-amber-800", bar: "border-l-amber-500" },
  "Dada imprecisa": { badge: "bg-orange-100 text-orange-800", bar: "border-l-orange-500" },
  "No verificable": { badge: "bg-slate-200 text-slate-700", bar: "border-l-slate-400" },
};

export function VerdictBadge({ label }: { label: VerdictLabel }) {
  return <span className={`rounded px-2 py-0.5 text-xs font-bold uppercase tracking-wide ${VERDICT_STYLE[label].badge}`}>{label}</span>;
}

export function fmtNumber(v: number | null | undefined, unit?: string | null): string {
  if (v == null) return "—";
  const n = Math.abs(v) >= 1000 || Number.isInteger(v) ? v.toLocaleString("ca-ES", { maximumFractionDigits: 0 }) : v.toLocaleString("ca-ES", { maximumFractionDigits: 2 });
  return unit ? `${n} ${unit}` : n;
}

/** El que necessita la targeta: serveix tant per al Verificador (`ClaimReport`) com per al Validador (`ValidatorClaim`). */
export type CardClaim = Pick<ClaimReport, "claim_id" | "text" | "kind" | "engine" | "verdict" | "access_key"> & { reasons?: string[] };

/** Targeta de veredicte: afirmació, xifra afirmada vs oficial, justificació, font oficial i etiquetes de transparència. */
export function VerdictCard({ claim }: { claim: CardClaim }) {
  const v = claim.verdict;
  if (!v) {
    const label = claim.kind === "opinion" ? "Opinió" : claim.kind === "factual" ? "Fet sense indicador comprovable" : "Sense afirmació verificable";
    return (
      <article className="rounded-lg border border-slate-200 bg-white p-4" data-testid="claim-card">
        <div className="mb-1 flex items-center gap-2 text-xs">
          <span className="rounded bg-slate-100 px-2 py-0.5 font-semibold uppercase text-slate-600">{label}</span>
          <span className="text-slate-400">no es verifica contra fonts oficials</span>
        </div>
        <p className="text-sm text-slate-700">«{claim.text}»</p>
        {claim.reasons && claim.reasons.length > 0 && <p className="mt-1 text-xs text-slate-400">{claim.reasons.join(" · ")}</p>}
      </article>
    );
  }
  const engines = claim.engine === "llm" || v.ai_assisted ? "llm" : "rules";
  return (
    <article className={`rounded-lg border border-l-4 border-slate-200 bg-white p-4 ${VERDICT_STYLE[v.label].bar}`} data-testid="claim-card">
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <VerdictBadge label={v.label} />
        <span className="text-xs text-slate-500">confiança {Math.round(v.confidence * 100)}%</span>
        {v.needs_review && (
          <span className="rounded bg-violet-100 px-2 py-0.5 text-[10px] font-bold uppercase text-violet-800" title="Confiança baixa o assistència d'IA: cal que una persona ho revisi">
            cal revisió humana
          </span>
        )}
        <span className="ml-auto"><MethodTag provider={engines === "llm" ? "llm" : "rules"} /></span>
      </div>
      <p className="mb-2 font-medium">«{claim.text}»</p>
      {(v.claimed_value != null || v.official_value != null) && (
        <dl className="mb-2 grid max-w-md grid-cols-3 gap-2 rounded bg-slate-50 p-3 text-sm">
          <div><dt className="text-[11px] uppercase text-slate-500">Afirmació</dt><dd className="font-semibold">{fmtNumber(v.claimed_value, v.unit)}</dd></div>
          <div><dt className="text-[11px] uppercase text-slate-500">Dada oficial</dt><dd className="font-semibold">{fmtNumber(v.official_value, v.unit)}</dd></div>
          <div><dt className="text-[11px] uppercase text-slate-500">Període</dt><dd className="font-semibold">{v.official_period ?? "—"}</dd></div>
        </dl>
      )}
      <p className="text-sm text-slate-700">{v.rationale}</p>
      <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs">
        {v.sources.map((s) => (
          <span key={s.series_id + s.api_url} className="flex items-center gap-1.5">
            <a className="font-semibold text-indigo-700 underline" href={s.human_url} target="_blank" rel="noreferrer noopener">
              Font oficial: {s.source_name} ↗
            </a>
            <span className="text-slate-400">{s.series_id}</span>
            {s.simulated && <span className="rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold uppercase text-amber-800" title="Dada simulada de la demo: no és una xifra real">simulada</span>}
            {s.stale && <span className="rounded bg-red-100 px-1.5 py-0.5 text-[10px] font-semibold text-red-700">cau caducada</span>}
          </span>
        ))}
        <Link className="ml-auto text-slate-500 underline" to={withKey(`/verificador/${claim.claim_id}`, claim.access_key)}>Veure evidència →</Link>
      </div>
    </article>
  );
}

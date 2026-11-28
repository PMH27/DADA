import { Link } from "react-router-dom";

import type { ValidationReport, ValidatorClaim, ValidatorCrossref, VerdictLabel } from "../../shared/api/client";
import { formatRelative } from "../../shared/format";
import { VerdictBadge, VerdictCard } from "../../shared/ui/VerdictCard";
import { ACCESS_TITLE, exportUrl, safeHttpUrl } from "./validatorApi";

const LABELS: VerdictLabel[] = ["Verdader", "Enganyós", "Falta context", "Dada imprecisa", "No verificable"];
const SUMMARY_TAG = "resum extractiu per regles (TextRank) — sense IA";
const EXTERNAL = { target: "_blank", rel: "noreferrer noopener" } as const;

/** Enllaç a un segon concret de YouTube: pestanya nova, sense embed ni scripts de tercers. */
export function Timestamp({ label, href }: { label: string; href: string | null }) {
  if (!href) return <span className="tabular-nums text-slate-400">{label}</span>;
  return (
    <a
      className="inline-flex items-center gap-1 rounded bg-indigo-50 px-1.5 py-0.5 text-xs font-semibold tabular-nums text-indigo-700 underline"
      href={href} {...EXTERNAL} title="Obre el vídeo en aquest moment (YouTube, pestanya nova)"
    >
      ▶ {label}<span className="sr-only"> (obre YouTube en una pestanya nova)</span>
    </a>
  );
}

function AccessNotice({ r, onPaste }: { r: ValidationReport; onPaste: (kind: "text" | "video") => void }) {
  const title = ACCESS_TITLE[r.access] ?? "Accés limitat";
  const blocked = r.run_id == null;
  if (r.access === "ok" && !r.limited && !r.provider_note) return null;
  return (
    <div
      role="status" data-testid="access-notice"
      className={`mb-4 rounded-lg border p-3 text-sm ${blocked ? "border-red-200 bg-red-50 text-red-900" : "border-amber-200 bg-amber-50 text-amber-900"}`}
    >
      {r.access !== "ok" && <p className="font-semibold">{title}</p>}
      {r.access !== "ok" && r.access_note && <p className="mt-0.5">{r.access_note}</p>}
      {r.limited && !blocked && (
        <p className="mt-1"><b>Només s'ha analitzat la part pública</b> (titular, entradeta i paràgrafs visibles): DADA no se salta cap mur de pagament.</p>
      )}
      {r.provider_note && <p className="mt-1 text-xs">{r.provider_note}</p>}
      {blocked && r.access !== "ok" && (
        <p className="mt-2 flex flex-wrap items-center gap-2">
          <span>No s'ha desat res.</span>
          <button
            type="button" className="rounded border border-current px-2 py-1 text-xs font-semibold"
            onClick={() => onPaste(r.source_type === "video_transcript" ? "video" : "text")}
          >
            {r.source_type === "video_transcript" ? "Enganxa la transcripció" : "Enganxa el text de la notícia"}
          </button>
        </p>
      )}
    </div>
  );
}

function CrossrefPanel({ items }: { items: ValidatorCrossref[] }) {
  if (!items.length) return null;
  return (
    <aside className="mt-2 rounded-lg border border-violet-200 bg-violet-50 p-3 text-sm" aria-label="Hemeroteca" data-testid="crossref-panel">
      <p className="text-xs font-bold uppercase tracking-wide text-violet-800">Hemeroteca · {items[0].label}</p>
      <ul className="mt-2 space-y-2">
        {items.map((c) => (
          <li key={c.statement_id} className="rounded bg-white p-2">
            <p className="text-slate-800">«{c.statement_text}»</p>
            <p className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-500">
              {c.actor_slug ? <Link className="font-semibold text-violet-800 underline" to={`/hemeroteca/${c.actor_slug}`}>{c.actor_name}</Link> : <span>{c.actor_name}</span>}
              <span>{new Date(c.said_at).toLocaleDateString("ca-ES")}</span>
              {safeHttpUrl(c.source_url) && <a className="underline" href={safeHttpUrl(c.source_url)!} {...EXTERNAL}>font ↗</a>}
              <span title="Coincidència temàtica i confiança de la heurística">tema {Math.round(c.topic_overlap * 100)}% · confiança {Math.round(c.confidence * 100)}%</span>
              <span className="rounded bg-violet-100 px-1.5 py-0.5 text-[10px] font-semibold uppercase text-violet-800">regles · heurística</span>
              {c.engine === "llm" && <span className="rounded bg-violet-200 px-1.5 py-0.5 text-[10px] font-semibold text-violet-900">assistit per IA</span>}
            </p>
          </li>
        ))}
      </ul>
      <p className="mt-2 text-xs text-violet-900">
        Candidata heurística, no una conclusió: només una persona pot afegir-la a l'Hemeroteca després de revisar-la.
      </p>
    </aside>
  );
}

const SPEAKER_HOW: Record<string, string> = {
  indicat: "indicat per tu",
  assignat: "parlant assignat per tu",
  etiqueta: "nom del parlant a la transcripció",
  atribuida: "atribuït pel text · heurística",
};

function ClaimBlock({ c }: { c: ValidatorClaim }) {
  return (
    <div data-testid="validator-claim">
      {(c.start_s != null || c.speaker || c.speaker_label) && (
        <div className="mb-1 flex flex-wrap items-center gap-2 text-xs text-slate-600">
          {c.start_s != null && <Timestamp label={c.timestamp} href={c.watch_url} />}
          {c.speaker_label && <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[11px]" data-testid="speaker-label">{c.speaker_label}</span>}
          {c.speaker ? (
            <span>
              Orador: <Link className="font-semibold underline" to={`/hemeroteca/${c.speaker.slug}`}>{c.speaker.name}</Link>{" "}
              <span className="text-slate-400">({SPEAKER_HOW[c.speaker.how] ?? SPEAKER_HOW.atribuida})</span>
            </span>
          ) : c.speaker_label ? (
            <span className="text-slate-400">parlant sense assignar</span>
          ) : null}
        </div>
      )}
      {c.context_ai && (
        <div className={`mb-1 rounded-[10px] p-2 text-xs ${c.context_ai.applied ? "bg-amber-50 text-amber-900" : "bg-slate-50 text-slate-600"}`} data-testid="context-ai">
          <span className="mr-1 rounded bg-violet-100 px-1.5 py-0.5 text-[10px] font-semibold text-violet-800">assistit per IA · {c.context_ai.model}</span>
          tipus: {c.context_ai.claim_type} · to: {c.context_ai.tone}
          {c.context_ai.applied && (
            <p className="mt-1">
              <b>Veredicte del motor: {c.context_ai.engine_label} → amb el context: {c.context_ai.effective_label}.</b> {c.context_ai.explanation}
            </p>
          )}
        </div>
      )}
      <VerdictCard claim={c} />
      <CrossrefPanel items={c.crossref} />
    </div>
  );
}

export function ReportView({ report: r, onPaste }: { report: ValidationReport; onPaste: (kind: "text" | "video") => void }) {
  const isVideo = r.source_type === "video_transcript";
  const videoLink = r.video_id && /^[A-Za-z0-9_-]{11}$/.test(r.video_id) ? `https://www.youtube.com/watch?v=${r.video_id}` : null;
  const link = safeHttpUrl(r.source_url) ?? videoLink;
  const analysed = r.run_id != null;

  return (
    <section className="mt-6" aria-label="Informe" data-testid="validator-report">
      <AccessNotice r={r} onPaste={onPaste} />

      <header className="mb-3">
        <h2 className="text-lg font-bold">{r.title || (isVideo ? "Vídeo sense títol" : "Notícia sense títol")}</h2>
        <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-slate-600">
          {r.outlet_name && <span>{r.outlet_name}</span>}
          {r.author && <span>{r.author}</span>}
          {r.published_at && <span>{formatRelative(r.published_at)}</span>}
          {link && <a className="font-semibold text-indigo-700 underline" href={link} {...EXTERNAL}>{isVideo ? "Obre el vídeo a YouTube ↗" : "Obre l'original ↗"}</a>}
          {analysed && r.ai_assisted ? (
            <span className="rounded bg-violet-100 px-1.5 py-0.5 text-[10px] font-semibold text-violet-800" data-testid="ai-tag" title="Un model d'IA ha intervingut en alguna classificació o extracció d'aquest informe: revisa-la.">
              assistit per IA · {r.provider}
            </span>
          ) : analysed ? (
            <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium text-slate-600" title="Càlcul determinista amb lèxics ca/es; no hi intervé cap model d'IA generativa">
              regles · sense IA generativa
            </span>
          ) : null}
        </p>
      </header>

      {analysed && (
        <>
          <div className="mb-4 flex flex-wrap items-center gap-2 text-sm" aria-label="Recompte">
            <span className="text-slate-500">{r.counts.claims_total ?? 0} frases analitzades · {r.counts.check_worthy ?? r.claims.length} verificables</span>
            {LABELS.map((l) => (r.counts[l] ? <span key={l} className="flex items-center gap-1"><VerdictBadge label={l} /><b>{r.counts[l]}</b></span> : null))}
            {r.counts.opinion ? <span className="rounded bg-slate-100 px-2 py-0.5 text-xs">{r.counts.opinion} opinió</span> : null}
          </div>

          <div className="mb-5 rounded-lg border border-slate-200 bg-white p-4" data-testid="validator-summary">
            <div className="mb-2 flex flex-wrap items-center gap-2">
              <h3 className="text-sm font-semibold">Resum</h3>
              <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium text-slate-600" title={r.summary.label}>{SUMMARY_TAG}</span>
            </div>
            {r.summary.sentences.length ? (
              <ul className="space-y-1 text-sm text-slate-700">
                {r.summary.sentences.map((s) => (
                  <li key={s.text} className="flex items-start gap-2">
                    {s.start_s != null && <Timestamp label={s.timestamp} href={s.watch_url} />}
                    <span>«{s.text}»</span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-sm text-slate-500">{r.limited ? "No es resumeix un contingut de pagament." : "No hi ha prou text per fer un resum."}</p>
            )}
            <p className="mt-2 text-[11px] text-slate-400">Frases literals del text (màxim 3, ≤ 300 caràcters), triades amb TF-IDF + PageRank. No s'hi escriu res de nou.</p>
          </div>

          {!!r.speakers?.length && (
            <div className="mb-5 rounded-lg border border-slate-200 bg-white p-4" data-testid="validator-speakers">
              <h3 className="mb-2 text-sm font-semibold">Parlants ({r.speakers.length})</h3>
              <ul className="space-y-1 text-sm">
                {r.speakers.map((s) => (
                  <li key={s.label} className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-[13px]">{s.label}</span>
                    <span aria-hidden="true" className="text-slate-400">→</span>
                    {s.actor_slug ? (
                      <Link className="font-semibold underline" to={`/hemeroteca/${s.actor_slug}`}>{s.actor_name}</Link>
                    ) : (
                      <span className="text-slate-500">sense assignar</span>
                    )}
                    <span className="text-xs text-slate-400">
                      {s.claims} {s.claims === 1 ? "afirmació verificable" : "afirmacions verificables"}
                      {s.how ? ` · ${SPEAKER_HOW[s.how]}` : ""}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}

          <h3 className="mb-2 text-sm font-semibold">Afirmacions verificables ({r.claims.length})</h3>
          <div className="space-y-4">
            {r.claims.map((c) => <ClaimBlock key={c.claim_id} c={c} />)}
            {r.claims.length === 0 && <p className="text-sm text-slate-500">No s'ha trobat cap afirmació verificable en aquest text.</p>}
          </div>

          {r.transcript && (
            <details className="mt-6 rounded-lg border border-slate-200 bg-white p-4" open data-testid="validator-transcript">
              <summary className="cursor-pointer text-sm font-semibold">Transcripció ({r.transcript.length} línies)</summary>
              <p className="mt-1 text-[11px] text-slate-400">Només és a aquesta resposta: DADA no la desa. Les marques de temps obren YouTube en una pestanya nova.</p>
              <ol className="mt-2 max-h-96 space-y-1 overflow-y-auto text-sm">
                {r.transcript.map((l, i) => (
                  <li key={`${l.start_s}-${i}`} className="flex items-start gap-2">
                    <span className="w-16 shrink-0"><Timestamp label={l.timestamp} href={l.watch_url} /></span>
                    <span className="text-slate-700">
                      {l.speaker && <b className="mr-1 font-mono text-[12px] text-slate-500">{l.speaker}:</b>}
                      {l.text}
                    </span>
                  </li>
                ))}
              </ol>
            </details>
          )}

          <div className="mt-6 flex flex-wrap items-center gap-2 text-sm">
            <span className="font-semibold">Exporta l'informe</span>
            {(["json", "csv", "md"] as const).map((f) => (
              <a key={f} className="rounded border border-slate-300 px-3 py-1.5 font-semibold" href={exportUrl(r.run_id!, f, r.access_key)} download>
                {f === "md" ? "Markdown" : f.toUpperCase()}
              </a>
            ))}
            <span className="text-xs text-slate-400">Afirmacions, veredictes, fonts oficials i segons; mai el text íntegre.</span>
          </div>
        </>
      )}

      <ul className="mt-6 flex flex-wrap gap-2 text-[11px] text-slate-500" aria-label="Transparència">
        {r.labels.map((l) => <li key={l} className="rounded bg-slate-100 px-2 py-0.5">{l}</li>)}
      </ul>
      <p className="mt-2 text-xs text-slate-500">{r.retention_note}</p>
      <p className="mt-1 text-xs text-slate-500">{r.disclaimer}</p>
    </section>
  );
}

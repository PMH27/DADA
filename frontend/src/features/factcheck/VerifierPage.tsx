import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";

import { api, type Capabilities, type ClaimSummary, type VerificationReport } from "../../shared/api/client";
import { formatRelative } from "../../shared/format";
import { VerdictBadge, VerdictCard } from "../../shared/ui/VerdictCard";

const MAX = 8000;

export function VerifierPage() {
  const qc = useQueryClient();
  const [text, setText] = useState("");
  const caps = useQuery({ queryKey: ["capabilities"], queryFn: () => api<Capabilities>("/api/system/capabilities"), retry: false });
  const examples = useQuery({ queryKey: ["fc-examples"], queryFn: () => api<{ title: string; text: string }[]>("/api/factcheck/examples") });
  // En remot l'historial és només per a l'administració (és text d'altres persones): sense token no es mostra i no es reintenta.
  const history = useQuery({ queryKey: ["fc-history"], queryFn: () => api<ClaimSummary[]>("/api/factcheck/claims?limit=12"), retry: false });
  const verify = useMutation({
    mutationFn: (t: string) =>
      api<VerificationReport>("/api/factcheck/verify", {
        method: "POST", headers: { "Content-Type": "application/json", "X-DADA-Client": "factcheck" }, body: JSON.stringify({ text: t }),
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["fc-history"] }),
  });
  const report = verify.data;
  const tooShort = text.trim().length < 10;

  return (
    <div className="max-w-4xl">
      <h1 className="text-xl font-bold">Verificador</h1>
      <p className="mb-4 text-sm text-slate-600">
        Enganxa un text: DADA n'aïlla les afirmacions verificables (dades, xifres, lleis), les separa de les opinions i les
        contrasta amb fonts oficials (INE, Idescat, Eurostat, Banc d'Espanya, BOE, DOGC). El veredicte el calcula un motor de
        regles; la IA no inventa mai xifres.
      </p>

      <div className="rounded-lg border border-slate-200 bg-white p-4">
        <label htmlFor="fc-text" className="mb-1 block text-sm font-semibold">Text a verificar</label>
        <textarea
          id="fc-text"
          className="h-36 w-full rounded border border-slate-300 p-3 text-sm"
          placeholder="Ex.: Segons l'INE, l'atur a Espanya és del 10,9% el tercer trimestre del 2026."
          value={text}
          maxLength={MAX}
          onChange={(e) => setText(e.target.value)}
        />
        <div className="mt-2 flex flex-wrap items-center gap-3">
          <button
            className="rounded bg-slate-900 px-4 py-2 text-sm font-semibold text-white disabled:opacity-40"
            disabled={tooShort || verify.isPending}
            onClick={() => verify.mutate(text.trim())}
          >
            {verify.isPending ? "Verificant…" : "Verificar"}
          </button>
          <select
            aria-label="Exemples"
            className="rounded border border-slate-300 bg-white px-2 py-2 text-sm"
            value=""
            onChange={(e) => e.target.value && setText(examples.data?.[Number(e.target.value)]?.text ?? "")}
          >
            <option value="">Carrega un exemple…</option>
            {examples.data?.map((ex, i) => <option key={ex.title} value={i}>{ex.title}</option>)}
          </select>
          <span className="ml-auto text-xs text-slate-400">{text.length}/{MAX}</span>
        </div>
        <p className="mt-2 text-[11px] text-slate-400">
          {caps.data?.deployment === "remote"
            ? "El text s'envia al servidor de DADA per analitzar-lo i no es conserva: només es desen les afirmacions verificables i els seus veredictes, 30 dies (retenció RGPD). "
            : "El text que enganxis es desa localment i s'elimina automàticament als 30 dies (retenció RGPD). "}
          No hi enganxis dades personals.
        </p>
      </div>

      {verify.isError && <p className="mt-4 text-red-700">No s'ha pogut verificar el text. Torna-ho a provar.</p>}

      {report && (
        <section className="mt-6" aria-label="Resultat">
          <div className="mb-3 flex flex-wrap items-center gap-2 text-sm">
            <h2 className="font-semibold">Resultat</h2>
            <span className="text-slate-500">{report.claims.length} frases analitzades</span>
            {(["Verdader", "Enganyós", "Falta context", "Dada imprecisa", "No verificable"] as const).map((l) =>
              report.counts[l] ? <span key={l} className="flex items-center gap-1"><VerdictBadge label={l} /><b>{report.counts[l]}</b></span> : null,
            )}
            {report.counts.opinion ? <span className="rounded bg-slate-100 px-2 py-0.5 text-xs">{report.counts.opinion} opinió</span> : null}
            {report.mode === "demo" && <span className="ml-auto rounded bg-amber-100 px-2 py-0.5 text-xs font-semibold text-amber-800">DEMO · dades oficials simulades</span>}
          </div>
          <div className="space-y-3">
            {report.claims.map((c) => <VerdictCard key={c.claim_id} claim={c} />)}
            {report.claims.length === 0 && <p className="text-slate-500">No s'ha trobat cap frase analitzable en aquest text.</p>}
          </div>
          <p className="mt-3 text-xs text-slate-500">{report.disclaimer}</p>
        </section>
      )}

      {history.data && history.data.length > 0 && (
        <section className="mt-10">
          <h2 className="mb-2 font-semibold">Verificacions recents</h2>
          <ul className="divide-y divide-slate-200 rounded-lg border border-slate-200 bg-white text-sm">
            {history.data.map((h) => (
              <li key={h.claim_id} className="flex items-center gap-3 p-3">
                {h.label && <VerdictBadge label={h.label} />}
                <Link className="min-w-0 flex-1 truncate hover:underline" to={`/verificador/${h.claim_id}`}>{h.text}</Link>
                <span className="shrink-0 text-xs text-slate-400">{formatRelative(h.created_at)}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

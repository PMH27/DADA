import { useEffect, useMemo, useState } from "react";

/** Revisió d'etiquetes per entrenar la IA de context local (ADR 0017, pas 3). Tot passa al navegador: el fitxer no s'envia enlloc. */
type Label = { claim_type: string; tone: string; nuance: string; reason: string; evidence_quote: string; confidence: number };
type Row = { id: string; source?: string; speaker?: string | null; claim: string; context: string; label: Label | null;
  needs_review: boolean; review_reason?: string | null; reviewed?: boolean };

const OPTIONS: Record<string, string[]> = {
  claim_type: ["xifra", "comparacio", "causal", "promesa", "exageracio", "opinio", "altre"],
  tone: ["assertiu", "matisat", "ironic", "exagerat", "neutre"],
  nuance: ["cap", "falta_context", "veritat_a_mitges"],
  reason: ["cap", "dada_selectiva", "comparacio_enganyosa", "causalitat_no_provada", "periode_inadequat", "exageracio", "omissio"],
};
const EMPTY: Label = { claim_type: "xifra", tone: "assertiu", nuance: "cap", reason: "cap", evidence_quote: "", confidence: 1 };

export function LabelReviewPage() {
  const [rows, setRows] = useState<Row[]>([]);
  const [name, setName] = useState("etiquetades.jsonl");
  const [all, setAll] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { document.title = "Revisió d'etiquetes · DADA"; }, []);

  const visible = useMemo(() => rows.map((r, i) => [r, i] as const).filter(([r]) => all || (r.needs_review && !r.reviewed)), [rows, all]);
  const pending = rows.filter((r) => r.needs_review && !r.reviewed).length;

  async function load(file: File | undefined) {
    setError(null);
    if (!file) return;
    try {
      const parsed = (await file.text()).split("\n").filter((l) => l.trim()).map((l) => JSON.parse(l) as Row);
      setRows(parsed);
      setName(file.name.replace(/\.jsonl$/, "") + "-revisades.jsonl");
    } catch {
      setError("El fitxer no és un JSONL vàlid (una afirmació per línia).");
    }
  }

  function update(i: number, patch: Partial<Label>) {
    setRows((rs) => rs.map((r, j) => (j === i ? { ...r, label: { ...(r.label ?? EMPTY), ...patch } } : r)));
  }
  function confirm(i: number) {
    setRows((rs) => rs.map((r, j) => (j === i ? { ...r, label: { ...(r.label ?? EMPTY), confidence: 1 }, needs_review: false, reviewed: true } : r)));
  }
  function discard(i: number) {
    setRows((rs) => rs.map((r, j) => (j === i ? { ...r, label: null, needs_review: true, reviewed: true } : r)));
  }
  function download() {
    const blob = new Blob([rows.map((r) => JSON.stringify(r)).join("\n") + "\n"], { type: "application/x-ndjson" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = name;
    a.click();
    URL.revokeObjectURL(a.href);
  }

  return (
    <div className="max-w-4xl">
      <h1 className="text-xl font-bold">Revisió d'etiquetes · IA de context</h1>
      <p className="mb-4 text-sm text-slate-600">
        Pas 3 de l'entrenament (docs/ia-local.md). Carrega el fitxer de la primera passada (<code>etiquetades.jsonl</code>): et mostra
        només els casos dubtosos. Corregeix-los, confirma'ls i descarrega el fitxer revisat. <b>Tot passa al teu navegador</b>: el fitxer
        no s'envia a cap servidor.
      </p>
      <div className="mb-4 flex flex-wrap items-center gap-3 text-sm">
        <label className="cursor-pointer rounded border border-slate-300 px-3 py-1.5 font-semibold">
          Carrega etiquetades.jsonl…
          <input type="file" accept=".jsonl,application/x-ndjson,text/plain" className="sr-only" aria-label="Fitxer d'etiquetes" onChange={(e) => { void load(e.target.files?.[0]); e.target.value = ""; }} />
        </label>
        {rows.length > 0 && (
          <>
            <span>{rows.length} afirmacions · <b>{pending}</b> per revisar</span>
            <label className="flex items-center gap-1"><input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} /> mostra-les totes</label>
            <button type="button" className="rounded bg-slate-900 px-3 py-1.5 font-semibold text-white" onClick={download}>Descarrega {name}</button>
          </>
        )}
        {error && <span role="alert" className="text-red-700">{error}</span>}
      </div>
      <ol className="space-y-3">
        {visible.map(([r, i]) => {
          const l = r.label ?? EMPTY;
          return (
            <li key={r.id} className="rounded-[12px] border border-slate-200 bg-white p-3 text-sm" data-testid="label-row">
              <p className="font-semibold">«{r.claim}»</p>
              <p className="mt-1 whitespace-pre-wrap text-xs text-slate-500">{r.context}</p>
              {r.review_reason && <p className="mt-1 text-xs text-amber-800">Motiu de la revisió: {r.review_reason}</p>}
              <div className="mt-2 flex flex-wrap items-center gap-2">
                {(["claim_type", "tone", "nuance", "reason"] as const).map((k) => (
                  <label key={k} className="flex items-center gap-1 text-xs">
                    <span className="text-slate-500">{k}</span>
                    <select aria-label={`${k} de ${r.id}`} className="rounded border border-slate-300 bg-white px-1.5 py-1" value={l[k]} onChange={(e) => update(i, { [k]: e.target.value })}>
                      {OPTIONS[k].map((o) => <option key={o} value={o}>{o}</option>)}
                    </select>
                  </label>
                ))}
              </div>
              <input aria-label={`Cita literal de ${r.id}`} className="mt-2 w-full rounded border border-slate-300 p-1.5 text-xs" placeholder="Cita literal del context que justifica el matís"
                value={l.evidence_quote} maxLength={200} onChange={(e) => update(i, { evidence_quote: e.target.value })} />
              <div className="mt-2 flex gap-2">
                <button type="button" className="rounded bg-emerald-600 px-3 py-1 text-xs font-semibold text-white" onClick={() => confirm(i)}>Confirma</button>
                <button type="button" className="rounded border border-slate-300 px-3 py-1 text-xs" onClick={() => discard(i)}>Descarta (no entrenar)</button>
                {r.reviewed && <span className="text-xs text-emerald-700">revisada</span>}
              </div>
            </li>
          );
        })}
      </ol>
      {rows.length > 0 && visible.length === 0 && <p className="text-sm text-emerald-700">No queda res per revisar. Descarrega el fitxer i passa al pas 4 (entrenament).</p>}
    </div>
  );
}

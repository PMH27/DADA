import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { api, type Capabilities, type TranscriptionJob } from "../../shared/api/client";
import { formatRelative } from "../../shared/format";
import { getTranscriptionJob, requestUrlTranscription, uploadForTranscription } from "./validatorApi";

const LANGS = [
  { id: "ca", label: "Català" },
  { id: "es", label: "Castellà" },
  { id: "auto", label: "Detecta-la" },
];

/** Feina en curs: es recorda al navegador perquè una transcripció llarga (20–60 min) no es perdi si es recarrega la pàgina. */
export const JOB_KEY = "dada.transcription.job";

function storedJob(): string | null {
  try { return window.localStorage.getItem(JOB_KEY); } catch { return null; }
}

function rememberJob(id: string | null) {
  try {
    if (id) window.localStorage.setItem(JOB_KEY, id);
    else window.localStorage.removeItem(JOB_KEY);
  } catch { /* navegació privada: no es recorda, però funciona igual */ }
}

/** Transcripció automàtica (ADR 0015): fitxer → Speechmatics (servidor, UE) · enllaç → l'ordinador de la persona.
 *  Quan acaba, el WebVTT amb parlants passa al quadre de transcripció i s'assignen els parlants com sempre. */
export function AutoTranscribe({
  caps, videoUrl, onTranscript,
}: {
  caps?: Capabilities["transcription"];
  videoUrl: string;
  onTranscript: (vtt: string, sourceUrl: string | null) => void;
}) {
  const [language, setLanguage] = useState("ca");
  const [jobId, setJobId] = useState<string | null>(storedJob);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [delivered, setDelivered] = useState<string | null>(null);

  const job = useQuery({
    queryKey: ["transcription-job", jobId],
    queryFn: () => getTranscriptionJob(jobId!),
    enabled: !!jobId,
    retry: false,
    refetchInterval: (q) => (q.state.data && ["done", "failed"].includes(q.state.data.status) ? false : 4000),
  });
  const data: TranscriptionJob | undefined = job.data;
  const waiting = data?.status === "queued" && data.backend === "worker";
  const workerBusy = data?.status === "running" && data.backend === "worker";
  // Mentre una feina espera l'ordinador, es torna a mirar si s'ha connectat (mateixa clau que la pàgina: una sola petició)
  const live = useQuery({
    queryKey: ["capabilities"], queryFn: () => api<Capabilities>("/api/system/capabilities"),
    enabled: waiting || workerBusy, refetchInterval: waiting || workerBusy ? 10_000 : false,
  });
  const seenAt = (live.data?.transcription ?? caps)?.worker_seen_at ?? null;
  const online = !!seenAt && Date.now() - new Date(seenAt).getTime() < 90_000;

  useEffect(() => {
    if (data?.status === "done" && data.transcript && delivered !== data.id) {
      setDelivered(data.id);
      rememberJob(null);
      onTranscript(data.transcript, data.source_url);
    }
    if (data?.status === "failed") rememberJob(null);
  }, [data, delivered, onTranscript]);

  useEffect(() => {  // feina recordada que ja no existeix (esborrada passades 24 h): s'oblida
    if (job.isError && jobId) { rememberJob(null); setJobId(null); }
  }, [job.isError, jobId]);

  if (!caps || (!caps.file && !caps.url)) return null;

  async function start(run: () => Promise<TranscriptionJob>) {
    setError(null);
    setBusy(true);
    try {
      const created = await run();
      rememberJob(created.id);
      setJobId(created.id);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  function onFile(file: File | undefined) {
    if (!file) return;
    if (caps && file.size > caps.max_upload_bytes) return setError("El fitxer és massa gran.");
    void start(() => uploadForTranscription(file, language));
  }

  const validUrl = /^https?:\/\/\S+$/i.test(videoUrl.trim());
  const pending = data && (data.status === "queued" || data.status === "running");

  return (
    <fieldset className="rounded-[12px] border border-sky-200 bg-sky-50/60 p-3" data-testid="auto-transcribe">
      <legend className="px-1 text-sm font-semibold">Transcripció automàtica</legend>
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <label className="flex items-center gap-1">
          <span className="text-xs text-slate-600">Llengua</span>
          <select aria-label="Llengua de l'àudio" className="rounded border border-slate-300 bg-white px-2 py-1 text-sm" value={language} onChange={(e) => setLanguage(e.target.value)}>
            {LANGS.map((l) => <option key={l.id} value={l.id}>{l.label}</option>)}
          </select>
        </label>
        {caps.file && (
          <label className={`cursor-pointer rounded border border-slate-300 bg-white px-3 py-1.5 font-semibold ${busy || pending ? "pointer-events-none opacity-50" : ""}`}>
            Transcriu un fitxer d'àudio o vídeo…
            <input type="file" accept="audio/*,video/*" className="sr-only" aria-label="Fitxer d'àudio o vídeo per transcriure"
              onChange={(e) => { onFile(e.target.files?.[0]); e.target.value = ""; }} />
          </label>
        )}
        {caps.url && (
          <button type="button" disabled={!validUrl || busy || !!pending}
            className="rounded border border-slate-300 bg-white px-3 py-1.5 font-semibold disabled:opacity-50"
            onClick={() => void start(() => requestUrlTranscription(videoUrl.trim(), language))}>
            Transcriu l'enllaç amb el meu ordinador
          </button>
        )}
      </div>
      <p className="mt-2 text-xs text-slate-500">
        {caps.file && <>Els fitxers es transcriuen al servidor amb Speechmatics (regió UE), amb parlants; DADA no desa l'àudio. </>}
        {caps.url && <>Els enllaços (YouTube…) els transcriu el teu ordinador, perquè YouTube bloqueja els servidors{" "}
          ({seenAt ? <>{online ? "connectat" : "vist per última vegada"} {formatRelative(seenAt)}</> : "ara no està connectat"}).</>}
      </p>
      {error && <p role="alert" className="mt-2 text-xs text-red-700">{error}</p>}
      {waiting && !online && (
        <div className="mt-2 rounded-[10px] bg-white p-3 text-xs text-slate-700" data-testid="worker-help">
          <p className="font-semibold">El teu ordinador no està connectat: la feina espera a la cua (no es perd).</p>
          <ol className="mt-1 list-decimal space-y-0.5 pl-5">
            <li>Un sol cop: <code>scripts\treballador-instal.ps1</code> (Python 3.14, Deno i els paquets de transcripció).</li>
            <li>Cada vegada: <code>scripts\treballador.ps1</code> i enganxa-hi el <code>WORKER_TOKEN</code> de Railway.</li>
            <li>Deixa la finestra oberta: quan es connecti, aquí veuràs «connectat» i la transcripció apareixerà sola.</li>
          </ol>
          <p className="mt-1 text-slate-500">Guia completa: <code>docs/transcripcio-local.md</code>. Mentrestant, també pots pujar un fitxer d'àudio o enganxar la transcripció de YouTube.</p>
        </div>
      )}
      {data && (
        <p className="mt-2 text-xs" role="status" data-testid="transcription-status">
          {data.status === "queued" && (online ? "A la cua: el teu ordinador la recollirà d'aquí a uns segons…" : "A la cua: esperant el teu ordinador…")}
          {data.status === "running" && (data.backend === "worker"
            ? (online
              ? `El teu ordinador hi està treballant (encarregada ${formatRelative(data.created_at)}). Un vídeo de 20 min tarda uns 3–6 min amb GPU i 20–40 amb CPU; pots tancar aquesta pàgina i tornar-hi.`
              : "El teu ordinador no respon. Si s'ha tancat el treballador, torna'l a engegar: la feina tornarà a la cua sola (com a molt en 30 min).")
            : "Transcrivint…")}
          {data.status === "failed" && <span className="text-red-700">No s'ha pogut transcriure: {data.error}</span>}
          {data.status === "done" && (
            <span className="text-emerald-800">
              Fet: {data.cues} línies i {data.speakers} {data.speakers === 1 ? "parlant" : "parlants"}. La transcripció és a sota: revisa-la i assigna els parlants.
              {data.simulated && " (Mode demo: transcripció simulada, no s'ha enviat cap àudio.)"}
            </span>
          )}
        </p>
      )}
    </fieldset>
  );
}

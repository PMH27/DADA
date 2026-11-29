import { useMutation, useQuery } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";

import { api, type ActorSummary, type Capabilities, type ValidationReport, type ValidatorExamples } from "../../shared/api/client";
import { AutoTranscribe } from "./AutoTranscribe";
import { ReportView } from "./ReportView";
import { SpeakerAssignment, toSpeakerMap } from "./SpeakerAssignment";
import { getRun, MAX_FILE_CHARS, postValidation, type ValidatorRequest } from "./validatorApi";

type Tab = "url" | "video" | "text";
const TABS: { id: Tab; label: string }[] = [
  { id: "url", label: "URL" },
  { id: "video", label: "Vídeo" },
  { id: "text", label: "Text" },
];
const INPUT = "w-full rounded border border-slate-300 p-2 text-sm";

export function ValidatorPage() {
  const [params, setParams] = useSearchParams();
  const [tab, setTab] = useState<Tab>("url");
  const [url, setUrl] = useState("");
  const [videoUrl, setVideoUrl] = useState("");
  const [transcript, setTranscript] = useState("");
  const [origin, setOrigin] = useState<"pasted" | "uploaded" | "transcribed">("pasted");
  const onAutoTranscript = useCallback((vtt: string, sourceUrl: string | null) => {
    setTranscript(vtt);
    setOrigin("transcribed");
    if (sourceUrl) setVideoUrl((cur) => cur.trim() || sourceUrl);  // en tornar a la pàgina, l'enllaç del vídeo també es recupera
  }, []);
  const [videoTitle, setVideoTitle] = useState("");
  const [channel, setChannel] = useState("");
  const [textTitle, setTextTitle] = useState("");
  const [text, setText] = useState("");
  const [textUrl, setTextUrl] = useState("");
  const [speaker, setSpeaker] = useState("");
  const [speakerMap, setSpeakerMap] = useState<Record<string, string>>({});
  const [fileError, setFileError] = useState<string | null>(null);
  const tabRefs = useRef<Record<Tab, HTMLButtonElement | null>>({ url: null, video: null, text: null });

  const examples = useQuery({ queryKey: ["validator-examples"], queryFn: () => api<ValidatorExamples>("/api/validator/examples") });
  const actors = useQuery({ queryKey: ["actors"], queryFn: () => api<ActorSummary[]>("/api/actors") });

  const caps = useQuery({ queryKey: ["capabilities"], queryFn: () => api<Capabilities>("/api/system/capabilities"), retry: false });
  const runParam = Number(params.get("run"));
  const keyParam = params.get("k"); // només en remot: clau d'accés de l'informe
  const saved = useQuery({
    queryKey: ["validator-run", runParam, keyParam], queryFn: () => getRun(runParam, keyParam),
    enabled: Number.isInteger(runParam) && runParam > 0, retry: false,
  });
  const analyse = useMutation({
    mutationFn: (req: ValidatorRequest) => postValidation(req),
    onSuccess: (r: ValidationReport) => {
      if (r.run_id) setParams(r.access_key ? { run: String(r.run_id), k: r.access_key } : { run: String(r.run_id) }, { replace: true });
      else setParams({}, { replace: true });
    },
  });
  // L'informe acabat de crear (amb la transcripció, que no es desa) té prioritat sobre el que es recupera de la BD.
  // Un informe sense run_id (accés bloquejat) només mana mentre la URL no apunti a un altre informe (`?run=`).
  const fresh = analyse.data && (analyse.data.run_id == null ? !params.has("run") : analyse.data.run_id === runParam) ? analyse.data : undefined;
  const report = fresh ?? saved.data;

  useEffect(() => { document.title = "Validador · DADA"; }, []);

  const speakerSlug = speaker || null;
  const hasTranscript = transcript.trim().length > 0;
  // Descàrrega d'URL en remot: tancada (`off`) o només per a l'administració (`token`). Enganxar text o transcripció sempre funciona.
  const fetchMode = caps.data?.url_fetch ?? "on";
  const urlBlocked =
    fetchMode === "off"
      ? "Aquest servidor no descarrega pàgines d'Internet. Enganxa el text de la notícia a la pestanya «Text»."
      : fetchMode === "token" && !caps.data?.admin
        ? "La descàrrega d'URL només és per a l'administració: introdueix el token d'administració (a dalt a la dreta) o enganxa el text a la pestanya «Text»."
        : null;
  const readyUrl = url.trim().length >= 4 && !urlBlocked;
  const readyVideo = hasTranscript || videoUrl.trim().length >= 4;
  const readyText = text.trim().length >= 20;
  const ready = tab === "url" ? readyUrl : tab === "video" ? readyVideo : readyText;

  function submit() {
    if (tab === "url") analyse.mutate({ kind: "url", url: url.trim(), speaker_slug: speakerSlug });
    else if (tab === "video" && hasTranscript)
      analyse.mutate({
        kind: "transcript", transcript, video_url: videoUrl.trim() || null, title: videoTitle.trim(), channel: channel.trim() || null,
        speaker_slug: speakerSlug, origin, speakers: toSpeakerMap(speakerMap),
      });
    else if (tab === "video") analyse.mutate({ kind: "url", url: videoUrl.trim(), speaker_slug: speakerSlug });
    else analyse.mutate({ kind: "text", title: textTitle.trim(), text, url: textUrl.trim() || null, speaker_slug: speakerSlug });
  }

  async function onFile(file: File | undefined) {
    setFileError(null);
    if (!file) return;
    if (file.size > MAX_FILE_CHARS * 4) return setFileError("El fitxer és massa gran (màxim ~400.000 caràcters).");
    const content = await file.text();
    if (content.length > MAX_FILE_CHARS) return setFileError("El fitxer és massa gran (màxim 400.000 caràcters).");
    setTranscript(content);
    setOrigin("uploaded");
  }

  function onTabKey(e: React.KeyboardEvent, i: number) {
    const next = e.key === "ArrowRight" ? (i + 1) % TABS.length : e.key === "ArrowLeft" ? (i + TABS.length - 1) % TABS.length : null;
    if (next == null) return;
    e.preventDefault();
    setTab(TABS[next].id);
    tabRefs.current[TABS[next].id]?.focus();
  }

  const loadingSaved = saved.isLoading && !report;

  return (
    <div className="max-w-4xl">
      <h1 className="text-xl font-bold">Validador de notícies i vídeos</h1>
      <p className="mb-4 text-sm text-slate-600">
        Analitza una notícia (URL o text) o la transcripció d'un vídeo: n'aïlla les afirmacions verificables i les contrasta amb fonts
        oficials. El veredicte el calcula un motor de regles; el resum és extractiu (frases literals) i no hi intervé cap IA generativa.
        DADA <b>no desa el text</b> de la notícia ni de la transcripció, només les afirmacions verificables i els seus veredictes.
      </p>

      <div className="rounded-lg border border-slate-200 bg-white p-4">
        <div role="tablist" aria-label="Tipus d'entrada" className="mb-4 inline-flex w-full max-w-md gap-0.5 rounded-[10px] bg-slate-100 p-0.5">
          {TABS.map((t, i) => (
            <button
              key={t.id} role="tab" id={`tab-${t.id}`} aria-selected={tab === t.id} aria-controls="validator-panel"
              tabIndex={tab === t.id ? 0 : -1} ref={(el) => { tabRefs.current[t.id] = el; }}
              onClick={() => setTab(t.id)} onKeyDown={(e) => onTabKey(e, i)}
              className={`flex-1 rounded-[8px] px-4 py-1.5 text-sm font-semibold transition-all ${tab === t.id ? "bg-white text-slate-900 shadow-[0_1px_3px_rgb(0_0_0/0.12)]" : "text-slate-600 hover:text-slate-900"}`}
            >
              {t.label}
            </button>
          ))}
        </div>

        <div role="tabpanel" id="validator-panel" aria-labelledby={`tab-${tab}`} tabIndex={0} className="space-y-3">
          {tab === "url" && (
            <>
              <div>
                <label htmlFor="v-url" className="mb-1 block text-sm font-semibold">Adreça de la notícia</label>
                <input id="v-url" className={INPUT} placeholder="https://www.mitja.cat/…" value={url} maxLength={2000} onChange={(e) => setUrl(e.target.value)} />
              </div>
              {urlBlocked && <p role="note" className="rounded bg-amber-50 p-2 text-xs text-amber-900">{urlBlocked}</p>}
              <p className="text-xs text-slate-500">
                DADA només baixa la pàgina que indiques, respectant el <code>robots.txt</code>, sense cookies ni identificar-se com a navegador.
                Si el mitjà ho bloqueja o és de pagament, ho sabràs i podràs enganxar-ne el text.
              </p>
              {examples.data && examples.data.url.length > 0 && (
                <select aria-label="Exemples de URL" className="rounded border border-slate-300 bg-white px-2 py-2 text-sm" value="" onChange={(e) => e.target.value && setUrl(e.target.value)}>
                  <option value="">Carrega una URL d'exemple (demo)…</option>
                  {examples.data.url.map((ex) => <option key={ex.value} value={ex.value}>{ex.title}</option>)}
                </select>
              )}
            </>
          )}

          {tab === "video" && (
            <>
              <div>
                <label htmlFor="v-video" className="mb-1 block text-sm font-semibold">Enllaç del vídeo (YouTube)</label>
                <input id="v-video" className={INPUT} placeholder="https://www.youtube.com/watch?v=…" value={videoUrl} maxLength={2000} onChange={(e) => setVideoUrl(e.target.value)} />
              </div>
              <AutoTranscribe caps={caps.data?.transcription} videoUrl={videoUrl} onTranscript={onAutoTranscript} />
              <div>
                <label htmlFor="v-transcript" className="mb-1 block text-sm font-semibold">Transcripció (enganxada o pujada)</label>
                <textarea
                  id="v-transcript" className={`${INPUT} h-36 font-mono`} value={transcript} maxLength={MAX_FILE_CHARS}
                  placeholder={"0:04 Segons l'INE, l'atur a Espanya és del 10,9% el tercer trimestre del 2026.\n0:14 …"}
                  onChange={(e) => { setTranscript(e.target.value); setOrigin("pasted"); }}
                />
                <p className="mt-1 text-xs text-slate-500">
                  DADA no baixa subtítols de YouTube. A YouTube, obre «Mostra la transcripció», copia-la i enganxa-la aquí amb les marques de
                  temps, o puja un fitxer <code>.vtt</code>/<code>.srt</code>/<code>.json</code> (amb parlants, el de <code>scripts/transcriu.py</code>). Si deixes la transcripció buida, només s'analitzen els vídeos d'exemple de la demo.
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-3">
                <label className="cursor-pointer rounded border border-slate-300 px-3 py-1.5 text-sm font-semibold">
                  Puja un fitxer…
                  <input type="file" accept=".vtt,.srt,.txt,.json,text/vtt,text/plain,application/json" className="sr-only" aria-label="Fitxer de transcripció" onChange={(e) => { void onFile(e.target.files?.[0]); e.target.value = ""; }} />
                </label>
                {transcript && <button type="button" className="text-xs text-slate-500 underline" onClick={() => { setTranscript(""); setOrigin("pasted"); }}>Esborra la transcripció</button>}
                {fileError && <span role="alert" className="text-xs text-red-700">{fileError}</span>}
              </div>
              {hasTranscript && (
                <SpeakerAssignment transcript={transcript} actors={actors.data ?? []} value={speakerMap} onChange={setSpeakerMap} />
              )}
              <div className="grid gap-3 sm:grid-cols-2">
                <div>
                  <label htmlFor="v-vtitle" className="mb-1 block text-xs font-semibold">Títol (opcional)</label>
                  <input id="v-vtitle" className={INPUT} value={videoTitle} maxLength={300} onChange={(e) => setVideoTitle(e.target.value)} />
                </div>
                <div>
                  <label htmlFor="v-channel" className="mb-1 block text-xs font-semibold">Canal (opcional)</label>
                  <input id="v-channel" className={INPUT} value={channel} maxLength={120} onChange={(e) => setChannel(e.target.value)} />
                </div>
              </div>
              {examples.data && (examples.data.video.length > 0 || examples.data.transcript) && (
                <div className="flex flex-wrap gap-2">
                  {examples.data.video.map((ex) => (
                    <button key={ex.value} type="button" className="rounded border border-slate-300 px-2 py-1 text-xs" onClick={() => { setVideoUrl(ex.value); setTranscript(""); }}>
                      Exemple: {ex.title}
                    </button>
                  ))}
                  {examples.data.transcript && (
                    <button
                      type="button" className="rounded border border-slate-300 px-2 py-1 text-xs"
                      onClick={() => { const t = examples.data!.transcript!; setVideoUrl(t.video_url); setVideoTitle(t.title); setTranscript(t.text); setOrigin("pasted"); }}
                    >
                      Exemple: transcripció amb marques de temps
                    </button>
                  )}
                </div>
              )}
            </>
          )}

          {tab === "text" && (
            <>
              <div className="grid gap-3 sm:grid-cols-2">
                <div>
                  <label htmlFor="v-ttitle" className="mb-1 block text-sm font-semibold">Titular (opcional)</label>
                  <input id="v-ttitle" className={INPUT} value={textTitle} maxLength={300} onChange={(e) => setTextTitle(e.target.value)} />
                </div>
                <div>
                  <label htmlFor="v-turl" className="mb-1 block text-sm font-semibold">Adreça original (opcional)</label>
                  <input id="v-turl" className={INPUT} placeholder="https://…" value={textUrl} maxLength={2000} onChange={(e) => setTextUrl(e.target.value)} />
                </div>
              </div>
              <div>
                <label htmlFor="v-text" className="mb-1 block text-sm font-semibold">Text de la notícia</label>
                <textarea id="v-text" className={`${INPUT} h-40`} value={text} maxLength={MAX_FILE_CHARS} placeholder="Enganxa aquí el text (per a mitjans que bloquegen l'accés o de pagament)." onChange={(e) => setText(e.target.value)} />
                <p className="mt-1 text-xs text-slate-500">{text.length.toLocaleString("ca-ES")}/{MAX_FILE_CHARS.toLocaleString("ca-ES")} · Només tu hi tens accés: DADA no fa cap petició de xarxa amb aquest mode.</p>
              </div>
              {examples.data?.text && (
                <button type="button" className="rounded border border-slate-300 px-2 py-1 text-xs" onClick={() => { const t = examples.data!.text!; setTextTitle(t.title); setText(t.text); }}>
                  Exemple: text enganxat
                </button>
              )}
            </>
          )}

          <div className="border-t border-slate-100 pt-3">
            <label htmlFor="v-speaker" className="mb-1 block text-sm font-semibold">
              Orador (opcional){tab === "video" && Object.keys(speakerMap).length > 0 && <span className="font-normal text-slate-500"> · només per a les línies sense parlant</span>}
            </label>
            <select id="v-speaker" className="rounded border border-slate-300 bg-white px-2 py-2 text-sm" value={speaker} onChange={(e) => setSpeaker(e.target.value)}>
              <option value="">Detecta'l del text (heurística)</option>
              {actors.data?.map((a) => <option key={a.slug} value={a.slug}>{a.name}</option>)}
            </select>
            <span className="ml-3 text-xs text-slate-500">Serveix per creuar les afirmacions amb l'Hemeroteca.</span>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <button className="rounded bg-slate-900 px-4 py-2 text-sm font-semibold text-white disabled:opacity-40" disabled={!ready || analyse.isPending} onClick={submit}>
              {analyse.isPending ? "Analitzant…" : "Analitza"}
            </button>
            {analyse.isPending && tab === "url" && <span className="text-xs text-slate-500">Pot trigar uns segons: DADA espera entre peticions al mitjà.</span>}
          </div>
          <p className="text-[11px] text-slate-400">
            El que s'analitza és contingut de tercers amb drets d'autor: no es desa el text, només les afirmacions verificables, els veredictes, les
            metadades públiques i un resum de ≤ 3 frases, que s'esborren als 30 dies (retenció RGPD). No hi enganxis dades personals.
          </p>
        </div>
      </div>

      {analyse.isError && <p role="alert" className="mt-4 rounded bg-red-50 p-3 text-sm text-red-800">{analyse.error.message}</p>}
      {saved.isError && !analyse.data && <p role="alert" className="mt-4 rounded bg-amber-50 p-3 text-sm text-amber-900">{saved.error.message}</p>}
      {loadingSaved && <p className="mt-4 text-slate-500">Carregant l'informe…</p>}
      {report && (
        <ReportView
          report={report}
          onPaste={(kind) => { setTab(kind); if (kind === "text" && url && !textUrl) setTextUrl(url.trim()); }}
        />
      )}
    </div>
  );
}

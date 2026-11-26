import { useMutation } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";

import { api, type CaptureResult } from "../../shared/api/client";
import { buildBookmarklet, decodeCapture, type CapturePayload } from "./bookmarklet";

function BookmarkletLink({ code }: { code: string }) {
  const ref = useRef<HTMLAnchorElement>(null);
  // React bloqueja els href «javascript:» (seguretat): s'assigna a mà, només per a aquest enllaç controlat per nosaltres
  useEffect(() => {
    ref.current?.setAttribute("href", code);
  }, [code]);
  return (
    <a
      ref={ref}
      data-testid="bookmarklet"
      onClick={(e) => e.preventDefault()}
      className="inline-block cursor-grab rounded bg-slate-900 px-3 py-2 text-sm font-semibold text-white"
    >
      Capturar a DADA
    </a>
  );
}

export function CapturePage() {
  const [draft, setDraft] = useState<CapturePayload | null>(() => decodeCapture(window.location.hash));
  const bookmarklet = useMemo(() => buildBookmarklet(window.location.origin), []);

  const save = useMutation({
    mutationFn: (p: CapturePayload) =>
      api<CaptureResult>("/api/segments", {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/json", "X-DADA-Client": "capture" },
        body: JSON.stringify({ title: p.title, summary: p.summary, url: p.url, published_at: p.published_at }),
      }),
    onSuccess: () => window.history.replaceState(null, "", window.location.pathname),
  });

  // El bookmarklet reutilitza la finestra «dada_captura»: una segona captura només canvia el fragment (no recarrega la pàgina)
  const { reset } = save;
  useEffect(() => {
    const onHash = () => {
      setDraft(decodeCapture(window.location.hash));
      reset();
    };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, [reset]);

  return (
    <div className="max-w-3xl">
      <h1 className="text-xl font-bold">Captura des del navegador</h1>
      <p className="mt-2 text-sm text-slate-600">
        Per a mitjans que no es poden llegir automàticament (El Periódico: el seu servidor només accepta navegadors; Público:
        sense RSS). Quan <strong>tu</strong> ja estàs llegint una notícia, el bookmarklet n'agafa només el titular, l'entradeta,
        la URL i la data i te les mostra aquí perquè les revisis abans de desar-les. No llegeix ni envia el cos de la notícia,
        no salta cap mur de pagament i no fa cap petició al mitjà.
      </p>

      <section className="my-5 rounded-lg border border-slate-200 bg-white p-4">
        <h2 className="mb-2 font-semibold">1. Instal·la el bookmarklet</h2>
        <p className="mb-3 text-sm text-slate-600">Arrossega aquest botó a la barra de preferits (o crea un preferit amb el codi de sota).</p>
        <BookmarkletLink code={bookmarklet} />
        <details className="mt-3 text-xs text-slate-500">
          <summary className="cursor-pointer">Veure el codi (és curt i auditable)</summary>
          <textarea readOnly className="mt-2 h-32 w-full rounded border border-slate-300 p-2 font-mono text-[11px]" value={bookmarklet} aria-label="Codi del bookmarklet" />
        </details>
        <p className="mt-3 text-xs text-slate-500">
          Només funciona des d'aquest origen ({window.location.origin}). L'endpoint rebutja peticions d'altres webs, d'altres
          hosts i de dominis que no siguin mitjans del catàleg.
        </p>
      </section>

      <section className="rounded-lg border border-slate-200 bg-white p-4">
        <h2 className="mb-2 font-semibold">2. Revisa i desa</h2>
        {!draft && !save.data && <p className="text-sm text-slate-500" data-testid="capture-empty">Encara no hi ha cap captura. Obre una notícia i prem el bookmarklet.</p>}

        {draft && !save.data && (
          <form
            className="space-y-3 text-sm"
            data-testid="capture-form"
            onSubmit={(e) => {
              e.preventDefault();
              save.mutate(draft);
            }}
          >
            <label className="block">
              <span className="text-xs font-semibold uppercase text-slate-500">Titular</span>
              <input className="mt-1 w-full rounded border border-slate-300 px-2 py-1" value={draft.title} onChange={(e) => setDraft({ ...draft, title: e.target.value })} />
            </label>
            <label className="block">
              <span className="text-xs font-semibold uppercase text-slate-500">Entradeta</span>
              <textarea className="mt-1 h-20 w-full rounded border border-slate-300 px-2 py-1" value={draft.summary} onChange={(e) => setDraft({ ...draft, summary: e.target.value })} />
            </label>
            <label className="block">
              <span className="text-xs font-semibold uppercase text-slate-500">URL</span>
              <input readOnly className="mt-1 w-full rounded border border-slate-200 bg-slate-50 px-2 py-1 text-slate-600" value={draft.url} />
            </label>
            <p className="rounded border border-amber-200 bg-amber-50 p-2 text-xs text-amber-900">
              Comprova que la URL i el titular són els de la notícia que estàs llegint: qualsevol web podria obrir aquesta pàgina amb dades
              inventades. DADA no consulta la URL; només la desa si és d'un mitjà del catàleg.
            </p>
            <p className="text-xs text-slate-500">Data de publicació: {draft.published_at ?? "no indicada (s'usarà l'hora actual)"}</p>
            <p className="rounded bg-slate-50 p-2 text-xs text-slate-600">
              Només es desen aquests quatre camps i el mitjà (deduït del domini). El titular passa pel mateix pipeline que qualsevol
              altre: agrupació en temes, termòmetre de framing i detecció d'afirmacions verificables.
            </p>
            <div className="flex items-center gap-3">
              <button type="submit" disabled={save.isPending} className="rounded bg-emerald-700 px-4 py-2 font-semibold text-white disabled:opacity-40">Desa a DADA</button>
              <button type="button" className="text-slate-500 underline" onClick={() => setDraft(null)}>Descarta</button>
            </div>
            {save.isError && (
              <p role="alert" className="text-red-700">
                No s'ha pogut desar: {save.error instanceof Error ? save.error.message : "error"}. Comprova que el domini és d'un mitjà del catàleg.
              </p>
            )}
          </form>
        )}

        {save.data && (
          <div data-testid="capture-result" className="space-y-2 text-sm">
            <p className="font-semibold">
              {save.data.status === "new" ? "Desat" : "Ja la teníem"} · {save.data.outlet_name}
            </p>
            <p className="text-slate-600">{save.data.notice}</p>
            {save.data.status === "new" && (
              <p className="text-slate-600">
                {save.data.claims} afirmacions detectades, {save.data.check_worthy} verificables.{" "}
                <Link className="underline" to="/">Veure als titulars</Link> · <Link className="underline" to="/temes">Temes</Link>
              </p>
            )}
          </div>
        )}
      </section>
    </div>
  );
}

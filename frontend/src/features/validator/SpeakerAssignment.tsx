import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import type { ActorSummary } from "../../shared/api/client";
import { detectSpeakers } from "./validatorApi";

/** Assignació dels parlants de la transcripció («SPEAKER_00 → Pedro Sánchez») ABANS de verificar.
 *  Valor del mapa: slug de l'actor; "" = sense assignar. Si la persona no toca res, s'usa l'actor suggerit pel nom de l'etiqueta. */
export function SpeakerAssignment({
  transcript, actors, value, onChange,
}: {
  transcript: string;
  actors: ActorSummary[];
  value: Record<string, string>;
  onChange: (next: Record<string, string>) => void;
}) {
  const [debounced, setDebounced] = useState(transcript);
  useEffect(() => {
    const t = setTimeout(() => setDebounced(transcript), 600);
    return () => clearTimeout(t);
  }, [transcript]);

  const detected = useQuery({
    queryKey: ["validator-speakers", debounced],
    queryFn: () => detectSpeakers(debounced),
    enabled: debounced.trim().length >= 3,
    retry: false,
    staleTime: Infinity,
  });

  // El mapa només té els parlants d'aquesta transcripció: els nous reben el suggeriment i la tria de la persona no es trepitja
  const data = detected.data;
  useEffect(() => {
    if (!data) return;
    const next = Object.fromEntries(data.speakers.map((s) => [s.label, value[s.label] ?? s.suggested_actor_slug ?? ""]));
    const same = Object.keys(next).length === Object.keys(value).length && Object.entries(next).every(([k, v]) => value[k] === v);
    if (!same) onChange(next);
  }, [data, value, onChange]);
  const speakers = data?.speakers ?? [];

  if (detected.isError) return <p role="alert" className="text-xs text-red-700">{detected.error.message}</p>;
  if (!speakers.length) {
    return detected.data && detected.data.cues > 0 ? (
      <p className="text-xs text-slate-500">
        No s'hi han detectat parlants. Per separar-los, la transcripció ha de portar etiquetes: <code>&lt;v Nom&gt;</code> (WebVTT),{" "}
        <code>SPEAKER_00:</code> o <code>Nom Cognom:</code> a l'inici de cada línia, o el JSON de WhisperX (<code>scripts/transcriu.py</code>).
      </p>
    ) : null;
  }

  return (
    <fieldset className="rounded-[12px] border border-slate-200 p-3">
      <legend className="px-1 text-sm font-semibold">Parlants ({speakers.length})</legend>
      <p className="mb-2 text-xs text-slate-500">
        Assigna cada parlant a una persona de l'Hemeroteca abans de verificar. Cada afirmació s'atribuirà a qui l'ha dita i es creuarà
        amb les seves declaracions anteriors. Els suggeriments surten del nom de l'etiqueta: revisa'ls.
      </p>
      <ul className="space-y-2">
        {speakers.map((s) => {
          const id = `spk-${s.label.replace(/[^\w-]/g, "_")}`;
          const current = value[s.label] ?? "";
          return (
            <li key={s.label} className="flex flex-wrap items-center gap-2 text-sm">
              <label htmlFor={id} className="min-w-[9rem] font-mono text-[13px]">
                {s.label} <span className="font-sans text-xs text-slate-400">({s.cues} {s.cues === 1 ? "intervenció" : "intervencions"})</span>
              </label>
              <span aria-hidden="true" className="text-slate-400">→</span>
              <select
                id={id} className="rounded border border-slate-300 bg-white px-2 py-1.5 text-sm" value={current}
                onChange={(e) => onChange({ ...value, [s.label]: e.target.value })}
              >
                <option value="">Sense assignar</option>
                {actors.map((a) => <option key={a.slug} value={a.slug}>{a.name}</option>)}
              </select>
              {s.suggested_actor_slug && current === s.suggested_actor_slug && (
                <span className="text-xs text-slate-400">suggerit pel nom</span>
              )}
            </li>
          );
        })}
      </ul>
    </fieldset>
  );
}

/** Mapa per a l'API: "" → null (sense assignar). */
export function toSpeakerMap(value: Record<string, string>): Record<string, string | null> | null {
  const entries = Object.entries(value);
  return entries.length ? Object.fromEntries(entries.map(([k, v]) => [k, v || null])) : null;
}

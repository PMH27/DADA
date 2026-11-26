import type { Framing } from "../api/client";

/** Etiqueta de transparència: indica si una sortida ve de regles deterministes o d'un model d'IA. */
export function MethodTag({ provider }: { provider: string }) {
  if (provider === "rules") {
    return (
      <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium text-slate-600" title="Càlcul determinista amb lèxics ca/es; no hi intervé cap model d'IA generativa">
        regles · sense IA generativa
      </span>
    );
  }
  return (
    <span className="rounded bg-violet-100 px-1.5 py-0.5 text-[10px] font-semibold text-violet-800" title={`Sortida assistida pel proveïdor d'IA «${provider}». Revisa-la abans de fer-ne ús.`}>
      assistit per IA · {provider}
    </span>
  );
}

export function SyntheticTag() {
  return (
    <span className="rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold uppercase text-amber-800">sintètic</span>
  );
}

const LABEL_STYLE: Record<string, string> = {
  informatiu: "bg-emerald-100 text-emerald-800",
  "emfàtic": "bg-amber-100 text-amber-800",
};

export function FramingLabel({ label, score }: { label: string; score: number | null }) {
  const style = LABEL_STYLE[label] ?? "bg-red-100 text-red-800";
  return (
    <span className={`rounded px-2 py-0.5 text-xs font-semibold ${style}`}>
      {label}
      {score != null && <span className="ml-1 tabular-nums opacity-70">{score.toFixed(0)}</span>}
    </span>
  );
}

export function MatchedTerms({ f }: { f: Framing }) {
  const chips = [
    ...f.matched_emotional.map((t) => ({ t, c: "bg-red-50 text-red-700", k: "emocional" })),
    ...f.matched_evaluative.map((t) => ({ t, c: "bg-violet-50 text-violet-700", k: "valoratiu" })),
    ...f.matched_clickbait.map((t) => ({ t, c: "bg-amber-50 text-amber-700", k: "clickbait" })),
  ];
  if (!chips.length) return null;
  return (
    <span className="inline-flex flex-wrap gap-1">
      {chips.map((c) => (
        <span key={c.k + c.t} className={`rounded px-1.5 py-0.5 text-[10px] ${c.c}`} title={c.k}>
          {c.t}
        </span>
      ))}
    </span>
  );
}

export const capitalize = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

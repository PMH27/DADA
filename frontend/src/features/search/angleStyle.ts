/** Etiqueta i color de cada angle (config/angles.yaml). El color mai no és l'única informació: sempre va amb el text. */
const STYLES: Record<string, { label: string; className: string }> = {
  economic: { label: "Econòmic", className: "bg-amber-100 text-amber-900" },
  social: { label: "Social", className: "bg-rose-100 text-rose-900" },
  politic: { label: "Polític / partidista", className: "bg-violet-100 text-violet-900" },
  judicial: { label: "Judicial / legal", className: "bg-slate-200 text-slate-900" },
  institucional: { label: "Institucional", className: "bg-sky-100 text-sky-900" },
  identitari: { label: "Identitari / nacional", className: "bg-orange-100 text-orange-900" },
  seguretat: { label: "Seguretat / ordre públic", className: "bg-red-100 text-red-900" },
  internacional: { label: "Internacional", className: "bg-teal-100 text-teal-900" },
  huma: { label: "Humà / testimonial", className: "bg-emerald-100 text-emerald-900" },
  indeterminat: { label: "Sense angle clar", className: "bg-slate-100 text-slate-600" },
};

export function angleStyle(key: string): { label: string; className: string } {
  return STYLES[key] ?? { label: key, className: "bg-slate-100 text-slate-700" };
}

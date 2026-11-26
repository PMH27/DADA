/** Temps relatiu en català: "fa 5 min", "fa 3 h", "fa 2 d". */
export function formatRelative(iso: string, now: Date = new Date()): string {
  const diffMs = now.getTime() - new Date(iso).getTime();
  const min = Math.round(diffMs / 60_000);
  if (min < 1) return "ara mateix";
  if (min < 60) return `fa ${min} min`;
  const h = Math.round(min / 60);
  if (h < 24) return `fa ${h} h`;
  return `fa ${Math.round(h / 24)} d`;
}

/** Valor d'un eix (-3..+3) amb signe explícit: "+2", "0", "-1". */
export function signed(n: number): string {
  return n > 0 ? `+${n}` : String(n);
}

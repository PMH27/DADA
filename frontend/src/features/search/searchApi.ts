import { api, type SearchResult } from "../../shared/api/client";

/** Ruta de la cerca: `q` net, `days` i un `drop` per cada terme que la persona ha tret. */
export function searchPath(q: string, days: number, drop: string[]): string {
  const params = new URLSearchParams({ q: q.trim(), days: String(days) });
  for (const d of drop) if (d.trim()) params.append("drop", d.trim());
  return `/api/search?${params.toString()}`;
}

export function searchTopic(q: string, days: number, drop: string[]): Promise<SearchResult> {
  return api<SearchResult>(searchPath(q, days, drop));
}

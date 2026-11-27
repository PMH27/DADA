/**
 * Base de l'API i token d'administració (ADR 0011).
 *
 * - `VITE_API_URL` (variable de *build* de Vercel) és l'origen de l'API remota, p. ex. `https://dada-api.up.railway.app`. Buida o
 *   absent = rutes relatives (`/api/…`): en desenvolupament les serveix el proxy de Vite.
 * - El token d'administració només viu a `sessionStorage` (es perd en tancar la pestanya) i només s'envia en la capçalera
 *   `Authorization` cap a l'API; mai va a la URL.
 */

const TOKEN_KEY = "dada.admin";

/** Uneix la base de l'API amb una ruta que comença per `/`. Treu les barres finals de la base. */
export function joinApi(base: string | undefined, path: string): string {
  const root = (base ?? "").trim().replace(/\/+$/, "");
  return root + path;
}

export const API_BASE: string = (import.meta.env?.VITE_API_URL as string | undefined) ?? "";

export const apiUrl = (path: string): string => joinApi(API_BASE, path);

export function getAdminToken(): string | null {
  try {
    return typeof sessionStorage === "undefined" ? null : sessionStorage.getItem(TOKEN_KEY);
  } catch {
    return null; // navegació privada o emmagatzematge bloquejat
  }
}

export function setAdminToken(token: string | null): void {
  try {
    if (typeof sessionStorage === "undefined") return;
    if (token) sessionStorage.setItem(TOKEN_KEY, token.trim());
    else sessionStorage.removeItem(TOKEN_KEY);
  } catch {
    /* sense emmagatzematge: el token només dura fins a recarregar */
  }
}

/** `Authorization: Bearer …` si hi ha token; `{}` si no. */
export function authHeaders(): Record<string, string> {
  const token = getAdminToken();
  return token ? { Authorization: `Bearer ${token}` } : {};
}

/** Afegeix `k=<clau>` a una ruta (informes i evidències remots). Sense clau, la ruta queda igual. */
export function withKey(path: string, key: string | null | undefined): string {
  if (!key) return path;
  return `${path}${path.includes("?") ? "&" : "?"}k=${encodeURIComponent(key)}`;
}

/** Descarrega un fitxer de l'API amb el token (un `<a href>` no pot enviar capçaleres). */
export async function downloadAuthed(path: string, filename: string): Promise<void> {
  const res = await fetch(apiUrl(path), { headers: authHeaders() });
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

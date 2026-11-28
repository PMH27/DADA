import { apiUrl, authHeaders, withKey } from "../../shared/api/base";
import type { DetectedSpeakers, TranscriptionJob, ValidationReport } from "../../shared/api/client";

/** Error amb el missatge que el backend adreça a la persona (`detail`), no un «422 Unprocessable Entity» genèric. */
export class ValidatorRequestError extends Error {}

const HEADERS = { "Content-Type": "application/json", Accept: "application/json", "X-DADA-Client": "validator" };

export type ValidatorRequest =
  | { kind: "url"; url: string; speaker_slug: string | null }
  | { kind: "text"; title: string; text: string; url: string | null; speaker_slug: string | null }
  | {
      kind: "transcript"; transcript: string; video_url: string | null; title: string; channel: string | null;
      speaker_slug: string | null; origin: "pasted" | "uploaded" | "transcribed";
      /** Parlant de la transcripció → slug de l'actor (null = sense assignar). */
      speakers?: Record<string, string | null> | null;
    };

export function detailMessage(body: unknown, fallback: string): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail.length) {
    const first = detail[0] as { msg?: string; loc?: unknown[] };
    const where = Array.isArray(first.loc) ? first.loc.filter((p) => p !== "body").join(".") : "";
    return `Dades no vàlides${where ? ` (${where})` : ""}${first.msg ? `: ${first.msg}` : ""}`;
  }
  return fallback;
}

export async function postValidation(req: ValidatorRequest): Promise<ValidationReport> {
  const { kind, ...body } = req;
  const res = await fetch(apiUrl(`/api/validator/${kind}`), {
    method: "POST", headers: { ...HEADERS, ...authHeaders() }, body: JSON.stringify(body),
  });
  if (!res.ok) {
    const parsed = await res.json().catch(() => null);
    throw new ValidatorRequestError(detailMessage(parsed, `L'anàlisi ha fallat (${res.status}). Torna-ho a provar.`));
  }
  return (await res.json()) as ValidationReport;
}

/** Parlants detectats i actor suggerit, per assignar-los abans de verificar. El backend no desa res. */
export async function detectSpeakers(transcript: string): Promise<DetectedSpeakers> {
  const res = await fetch(apiUrl("/api/validator/transcript/speakers"), {
    method: "POST", headers: { ...HEADERS, ...authHeaders() }, body: JSON.stringify({ transcript }),
  });
  if (!res.ok) {
    const parsed = await res.json().catch(() => null);
    throw new ValidatorRequestError(detailMessage(parsed, `No s'han pogut detectar els parlants (${res.status}).`));
  }
  return (await res.json()) as DetectedSpeakers;
}

async function transcriptionCall(path: string, init: RequestInit): Promise<TranscriptionJob> {
  const res = await fetch(apiUrl(path), { ...init, headers: { Accept: "application/json", ...authHeaders(), ...(init.headers ?? {}) } });
  if (!res.ok) {
    const parsed = await res.json().catch(() => null);
    throw new ValidatorRequestError(detailMessage(parsed, `La transcripció ha fallat (${res.status}).`));
  }
  return (await res.json()) as TranscriptionJob;
}

/** Puja l'àudio o el vídeo tal qual (cos binari): el servidor el passa a Speechmatics i no el desa. */
export const uploadForTranscription = (file: File, language: string) =>
  transcriptionCall(`/api/transcription/jobs/file?language=${encodeURIComponent(language)}`, {
    method: "POST", body: file, headers: { "X-DADA-Client": "validator", "Content-Type": file.type || "application/octet-stream" },
  });

/** Encarrega a l'ordinador de la persona la transcripció d'un enllaç (YouTube…). */
export const requestUrlTranscription = (url: string, language: string) =>
  transcriptionCall("/api/transcription/jobs/url", {
    method: "POST", body: JSON.stringify({ url, language }), headers: { ...HEADERS },
  });

export const getTranscriptionJob = (id: string) => transcriptionCall(`/api/transcription/jobs/${encodeURIComponent(id)}`, { method: "GET" });

export async function getRun(id: number, key?: string | null): Promise<ValidationReport> {
  const res = await fetch(apiUrl(withKey(`/api/validator/runs/${id}`, key)), { headers: { Accept: "application/json", ...authHeaders() } });
  if (!res.ok) {
    const parsed = await res.json().catch(() => null);
    throw new ValidatorRequestError(detailMessage(parsed, "No s'ha pogut carregar l'informe."));
  }
  return (await res.json()) as ValidationReport;
}

/** Només es renderitza com a enllaç una URL http(s): mai `javascript:`/`data:` (les URL de tercers poden venir d'un camp lliure). */
export function safeHttpUrl(url: string | null | undefined): string | null {
  if (!url) return null;
  try {
    const u = new URL(url);
    return u.protocol === "http:" || u.protocol === "https:" ? u.href : null;
  } catch {
    return null;
  }
}

export const exportUrl = (runId: number, format: "json" | "csv" | "md", key?: string | null) =>
  apiUrl(withKey(`/api/validator/runs/${runId}/export?format=${format}`, key));

/** Un fitxer pujat es llegeix al navegador i només se'n envia el text al backend (que no el desa). */
export const MAX_FILE_CHARS = 400_000;

export const ACCESS_TITLE: Record<string, string> = {
  ok: "",
  url_no_permesa: "Aquesta adreça no es pot analitzar",
  bloquejat_robots: "El mitjà no permet l'accés automàtic (robots.txt)",
  bloquejat: "El mitjà ha bloquejat l'accés automàtic",
  paywall: "Contingut de pagament",
  no_trobat: "Pàgina no trobada",
  no_html: "L'adreça no és una pàgina web",
  massa_gran: "La pàgina és massa gran",
  error_xarxa: "No s'ha pogut connectar amb el mitjà",
  error_http: "El mitjà ha respost amb un error",
  demo_sense_xarxa: "Mode demo: sense accés a Internet",
  text_insuficient: "No s'ha trobat prou text a la pàgina",
  sense_transcripcio: "Falta la transcripció del vídeo",
  massa_peticions: "El servidor té massa peticions ara mateix",
};

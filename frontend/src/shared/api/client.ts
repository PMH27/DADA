/**
 * Client HTTP mínim cap al backend. En local, rutes relatives (proxy de Vite a /api); en remot, `VITE_API_URL` (vegeu `base.ts`).
 * Si hi ha token d'administració, s'envia a `Authorization`. `npm run gen:api` genera els tipus OpenAPI (no s'usa).
 */

import { apiUrl, authHeaders } from "./base";

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = { Accept: "application/json", ...authHeaders(), ...(init?.headers as Record<string, string> | undefined) };
  const res = await fetch(apiUrl(path), { ...init, headers });
  if (!res.ok) throw new ApiError(res.status, `${res.status} ${res.statusText} (${path})`);
  return (await res.json()) as T;
}

/** Què permet el servidor (`GET /api/system/capabilities`). */
export interface Capabilities {
  deployment: "local" | "remote";
  mode: "demo" | "live";
  url_fetch: "on" | "token" | "off";
  admin_configured: boolean;
  admin: boolean;
  /** Transcripció automàtica (ADR 0015): fitxers via Speechmatics · enllaços via l'ordinador de la persona. */
  transcription?: { file: boolean; url: boolean; worker_seen_at: string | null; max_upload_bytes: number };
}

export interface TranscriptionJob {
  id: string;
  kind: "file" | "url";
  backend: "speechmatics" | "worker" | "demo";
  status: "queued" | "running" | "done" | "failed";
  language: string;
  source_url: string | null;
  error: string | null;
  transcript: string | null;
  speakers: number;
  cues: number;
  simulated: boolean;
  created_at: string;
  updated_at: string;
  note: string;
}

// --- Tipus (reflecteixen els esquemes públics del backend) ---

export interface Health {
  status: string;
  version: string;
  mode: "demo" | "live";
  ai_provider: string;
  ai_effective: string;
  counts: { outlets: number; articles: number; actors: number };
  sources_failing?: number;
}

export interface AxisValue {
  valor: number;
  justificacio: string;
  fonts: string[];
}

export interface Outlet {
  slug: string;
  name: string;
  country: string;
  language: string;
  homepage: string | null;
  spectrum: { esquerra_dreta?: AxisValue | null; nacional?: AxisValue | null; fiabilitat?: AxisValue | null };
  ownership: { grup?: string | null; verificat?: boolean };
  status: "provisional" | "revisat";
  reviewer: string | null;
  active: boolean;
  article_count: number;
}

export interface Article {
  id: number;
  outlet_slug: string;
  outlet_name: string;
  title: string;
  summary: string;
  url: string;
  published_at: string;
  is_synthetic: boolean;
}

export interface ArticlePage {
  total: number;
  items: Article[];
}

export interface SpectrumAxes {
  criteris: string[];
  eixos: Record<string, { nom: string; descripcio: string; etiquetes?: Record<string, string> }>;
}

// --- Anàlisi (Bloc 2) ---

export interface CoverageBand {
  id: string;
  label: string;
  total: number;
  covering: number;
  pct: number | null;
  covering_outlets: string[];
  missing_outlets: string[];
}

export interface AxisCoverage {
  axis: string;
  bands: CoverageBand[];
}

export interface BlindspotRef {
  axis: string;
  covering_band: string;
  ignoring_band: string;
}

export interface TopicSummary {
  id: number;
  label: string;
  article_count: number;
  outlet_count: number;
  first_at: string;
  last_at: string;
  coverage: AxisCoverage[];
  avg_framing: number | null;
  blindspots: BlindspotRef[];
  has_synthetic: boolean;
}

export interface Framing {
  score: number;
  label: string;
  clickbait: number;
  evaluative: number;
  emotional: number;
  evaluative_ratio: number;
  matched_clickbait: string[];
  matched_evaluative: string[];
  matched_emotional: string[];
  quoted_actors: string[];
  quote_count: number;
  provider: string;
}

export interface TopicArticle {
  id: number;
  outlet_slug: string;
  outlet_name: string;
  bands: Record<string, string | null>;
  title: string;
  summary: string;
  url: string;
  published_at: string;
  is_synthetic: boolean;
  framing: Framing | null;
}

export interface OutletInTopic {
  outlet_slug: string;
  outlet_name: string;
  bands: Record<string, string | null>;
  articles: number;
  score: number | null;
  label: string | null;
  clickbait: number | null;
  evaluative: number | null;
  emotional: number | null;
  quoted_actors: string[];
}

export interface TopicDetail extends TopicSummary {
  articles: TopicArticle[];
  outlet_framing: OutletInTopic[];
}

export interface BlindspotSide {
  id: string;
  label: string;
  pct: number;
  covering: number;
  total: number;
}

export interface BlindspotAlert {
  topic_id: number;
  topic_label: string;
  axis: string;
  covering: BlindspotSide;
  ignoring: BlindspotSide;
  severity: number;
  article_count: number;
  outlet_count: number;
  covering_outlets: string[];
  ignoring_outlets: string[];
  has_synthetic: boolean;
}

export interface OutletFraming {
  outlet_slug: string;
  outlet_name: string;
  bands: Record<string, string | null>;
  articles: number;
  avg_score: number;
  label: string;
  clickbait: number;
  evaluative: number;
  emotional: number;
  quote_count: number;
  top_actors: { name: string; count: number }[];
}

export interface FramingConfig {
  weights: { clickbait: number; evaluative: number; emotional: number };
  bands: [number, string][];
}

export interface AIStatus {
  requested: string;
  effective: string;
  model: string | null;
  prompt_version: string | null;
  generative: boolean;
  warning: string | null;
  decisions_logged: number;
  ai_assisted_decisions: number;
}

export const AXIS_LABEL: Record<string, string> = {
  esquerra_dreta: "Esquerra ↔ Dreta",
  nacional: "Centralisme ↔ Sobiranisme",
};

// --- Verificador, hemeroteca i transparència (Bloc 3) ---

export type VerdictLabel = "Verdader" | "Enganyós" | "Falta context" | "Dada imprecisa" | "No verificable";

export interface VerdictSource {
  source: string;
  source_name: string;
  series_id: string;
  human_url: string;
  api_url: string;
  queried_at: string;
  simulated: boolean;
  from_cache: boolean;
  stale: boolean;
}

export interface VerdictCheck {
  name: string;
  passed: boolean | null;
  detail: string;
}

export interface Verdict {
  label: VerdictLabel;
  rationale: string;
  confidence: number;
  needs_review: boolean;
  claimed_value: number | null;
  official_value: number | null;
  official_period: string | null;
  unit: string | null;
  difference: number | null;
  difference_kind: string | null;
  rule: string;
  checks: VerdictCheck[];
  sources: VerdictSource[];
  ai_assisted: boolean;
}

export interface ClaimReport {
  claim_id: number;
  segment_id: number;
  text: string;
  kind: "factual" | "opinion" | "unknown";
  check_worthy: boolean;
  classification_confidence: number;
  reasons: string[];
  engine: string;
  slots: Record<string, unknown> | null;
  indicator_id: string | null;
  verdict: Verdict | null;
  /** Només en remot: clau (`?k=`) per obrir el detall de l'afirmació. */
  access_key?: string | null;
}

export interface VerificationReport {
  mode: "demo" | "live";
  provider: string;
  language: string | null;
  segments: number;
  claims: ClaimReport[];
  counts: Record<string, number>;
  disclaimer: string;
}

export interface ClaimSummary {
  claim_id: number;
  text: string;
  kind: string;
  label: VerdictLabel | null;
  confidence: number | null;
  needs_review: boolean | null;
  official_period: string | null;
  simulated: boolean;
  created_at: string;
}

export interface ClaimDetail {
  claim_id: number;
  text: string;
  kind: string;
  check_worthy: boolean;
  slots: Record<string, unknown>;
  segment_text: string;
  language: string | null;
  source_type: string;
  created_at: string;
  label: VerdictLabel | null;
  confidence: number | null;
  needs_review: boolean | null;
  rationale: string | null;
  details: {
    match?: string;
    indicator?: string;
    indicator_name?: string;
    series_points?: { period: string; value: number }[];
    checks?: VerdictCheck[];
    sources?: VerdictSource[];
    rule?: string;
    unit?: string | null;
    official_period?: string | null;
    candidates?: { identifier: string; title: string; date: string; source: string; url: string }[];
  };
  evidence: { source: string; series_id: string; value: number | null; unit: string | null; period: string | null; url: string; queried_at: string; simulated: boolean }[];
  rules: { rate: { exact_abs: number; imprecise_abs: number }; level: { exact_rel: number; imprecise_rel: number }; approx_factor: number };
  disclaimer: string;
}

export interface StatementOut {
  id: number;
  kind: "statement" | "vote";
  text: string;
  topic: string | null;
  said_at: string;
  vote: string | null;
  source: string | null;
  source_url: string | null;
  is_synthetic: boolean;
}

export interface ActorSummary {
  slug: string;
  name: string;
  role: string | null;
  party: string | null;
  is_synthetic: boolean;
  statements: number;
  votes: number;
  pending: number;
  confirmed: number;
}

export interface ContradictionOut {
  id: number;
  actor_slug: string;
  actor_name: string;
  status: "pendent_revisio" | "confirmada" | "descartada";
  confidence: number;
  topic_overlap: number;
  engine: string;
  earlier: StatementOut;
  later: StatementOut;
  reviewer: string | null;
  reviewed_at: string | null;
  note: string | null;
  notice: string;
}

export interface ActorDetail {
  actor: ActorSummary;
  timeline: StatementOut[];
  contradictions: ContradictionOut[];
}

export interface SearchHit {
  actor_slug: string;
  actor_name: string;
  snippet: string;
  statement: StatementOut;
}

export interface Overview {
  ai: AIStatus & { providers: { id: string; description: string }[] };
  methodology: {
    framing: FramingConfig;
    clustering: Record<string, number>;
    blindspot: { thresholds: Record<string, number> };
    verdict_rules: { rate: { exact_abs: number; imprecise_abs: number }; level: { exact_rel: number; imprecise_rel: number }; approx_factor: number; review_below: number };
    indicators: { id: string; name: string; source: string; live: boolean }[];
  };
  data_protection: {
    mode: string;
    retention: { articles_days: number; segments_days: number; ai_log_days: number };
    stores: { name: string; contents: string; personal_data: string; retention: string }[];
    local_only: string;
  };
  human_oversight: { pending_contradictions: number; verdicts_needing_review: number; outlets_provisional: number; outlets_total: number };
  principles: string[];
  limitations: string[];
}

export interface RetentionReport {
  dry_run: boolean;
  run_at: string;
  cutoffs: Record<string, string>;
  deleted: Record<string, number>;
}

// --- «Com s'explica»: comparació d'un tema segons com exposa la informació (regles, sense IA generativa) ---

export type ExplainSort = "data" | "carrega" | "veus" | "enfocament";

export interface FocusOut {
  primary: string;
  primary_label: string;
  secondary: string[];
  scores: Record<string, number>;
  matched: Record<string, string[]>;
  engine: string;
  approximate: boolean;
}

/** Classificació HUMANA del mitjà (YAML revisat). */
export interface OutletClassification {
  esquerra_dreta: { valor: number; fonts: number } | null;
  nacional: { valor: number; fonts: number } | null;
  estat: string;
  revisor: string | null;
  revisat_el: string | null;
  propietat_verificada: boolean;
}

/** Anàlisi AUTOMÀTICA del text d'aquest titular (regles). */
export interface TextAnalysis {
  framing: Framing | null;
  focus: FocusOut;
  voices: string[];
  quote_count: number;
  engine: string;
  ai_assisted: boolean;
}

export interface ExplainRow {
  article_id: number;
  title: string;
  summary: string;
  url: string;
  published_at: string;
  outlet_slug: string;
  outlet_name: string;
  classification: OutletClassification;
  analysis: TextAnalysis;
}

export interface ExplainOut {
  topic_id: number;
  label: string;
  sort: ExplainSort;
  order: "asc" | "desc";
  notice: string;
  limits: string[];
  focus_labels: Record<string, string>;
  focus_distribution: Record<string, number>;
  voices: { name: string; outlets: string[]; count: number }[];
  rows: ExplainRow[];
}

// --- Captura des del navegador (bookmarklet) ---

export interface CaptureResult {
  status: "new" | "duplicate";
  outlet_slug: string;
  outlet_name: string;
  article_id: number | null;
  url: string;
  segments: number;
  claims: number;
  check_worthy: number;
  notice: string;
}

// --- Validador de notícies (URL) i vídeos (transcripció) · Fase 2 ---

export type ValidatorAccess =
  | "ok" | "url_no_permesa" | "bloquejat_robots" | "bloquejat" | "paywall" | "no_trobat" | "no_html" | "massa_gran"
  | "error_xarxa" | "error_http" | "demo_sense_xarxa" | "text_insuficient" | "sense_transcripcio" | "massa_peticions";

export interface ValidatorSpeaker {
  slug: string;
  name: string;
  how: "indicat" | "atribuida";
}

/** Candidata «possible contradicció — pendent de revisió humana» (mai és una `Contradiction` de l'Hemeroteca). */
export interface ValidatorCrossref {
  label: string;
  statement_id: number;
  statement_text: string;
  said_at: string;
  source_url: string | null;
  kind: string;
  vote: string | null;
  actor_slug: string | null;
  actor_name: string | null;
  topic_overlap: number;
  confidence: number;
  engine: string;
  needs_review: boolean;
}

export interface ValidatorClaim {
  claim_id: number;
  text: string;
  kind: "factual" | "opinion" | "unknown";
  classification_confidence: number;
  engine: string;
  ai_assisted: boolean;
  slots: Record<string, unknown>;
  indicator_id: string | null;
  start_s: number | null;
  timestamp: string;
  watch_url: string | null;
  speaker: ValidatorSpeaker | null;
  /** Etiqueta del parlant a la transcripció (SPEAKER_00, «Pedro Sánchez»…), si n'hi ha. */
  speaker_label?: string | null;
  /** Matís de la IA local (assistit per IA): només rebaixa «Verdader» → «Falta context». */
  context_ai?: {
    claim_type: string; tone: string; nuance: string; reason: string; evidence_quote: string; confidence: number;
    applied: boolean; engine_label: string | null; effective_label: string | null; explanation: string | null; model: string;
  } | null;
  verdict: Verdict | null;
  crossref: ValidatorCrossref[];
}

export interface ValidatorSpeakerSummary {
  label: string;
  actor_slug: string | null;
  actor_name: string | null;
  how: "assignat" | "etiqueta" | null;
  claims: number;
}

/** Previsualització dels parlants d'una transcripció (`POST /api/validator/transcript/speakers`, no desa res). */
export interface DetectedSpeakers {
  format: "json" | "vtt_srt" | "timestamped" | "plain";
  cues: number;
  speakers: { label: string; cues: number; suggested_actor_slug: string | null; suggested_actor_name: string | null }[];
}

export interface ValidatorSummarySentence {
  text: string;
  start_s: number | null;
  timestamp: string;
  watch_url: string | null;
  score: number;
}

export interface ValidatorTranscriptLine {
  start_s: number | null;
  timestamp: string;
  text: string;
  watch_url: string | null;
  speaker?: string | null;
}

export interface ValidationReport {
  run_id: number | null;
  source_type: "article_url" | "pasted_text" | "video_transcript";
  origin: "fetched" | "pasted" | "uploaded" | "mock";
  access: ValidatorAccess;
  access_note: string;
  limited: boolean;
  title: string;
  author: string | null;
  outlet_slug: string | null;
  outlet_name: string | null;
  source_url: string | null;
  video_id: string | null;
  published_at: string | null;
  language: string | null;
  provider: string;
  provider_note: string | null;
  ai_assisted: boolean;
  summary: { method: string; label: string; sentences: ValidatorSummarySentence[] };
  counts: Record<string, number>;
  claims: ValidatorClaim[];
  speakers?: ValidatorSpeakerSummary[];
  transcript: ValidatorTranscriptLine[] | null;
  /** Només en remot: clau (`?k=`) per tornar a obrir l'informe. */
  access_key?: string | null;
  labels: string[];
  disclaimer: string;
  retention_note: string;
}

export interface ValidatorExamples {
  url: { title: string; value: string }[];
  video: { title: string; value: string }[];
  text: { title: string; text: string } | null;
  transcript: { video_url: string; title: string; text: string } | null;
}

/** Estat de la ingesta d'un mitjà (`GET /api/sources/health`). Només codis d'error curts. */
export interface SourceHealth {
  outlet_slug: string;
  outlet_name: string;
  status: "pendent" | "ok" | "intermitent" | "caiguda" | "sense_feed";
  last_attempt_at: string | null;
  last_success_at: string | null;
  last_error: string | null;
  consecutive_failures: number;
  last_items: number;
}

/** Proposta automàtica de classificació d'un mitjà (ADR 0014): sempre pendent de revisió humana. */
export interface OutletAxisProposal {
  axis: "esquerra_dreta" | "nacional";
  human_value: number | null;
  proposed_value: number | null;
  confidence: "sense prou dades" | "baixa" | "mitjana" | "alta";
  differs: boolean;
  note: string | null;
  text: {
    value: number | null; score: number; hits: number; articles: number; confidence: string;
    evidence: { term: string; side: number; articles: number; why: string }[];
    examples: { title: string; url: string; published_at: string; term: string }[];
  };
  wikidata: { qid: string | null; url: string | null; value: number | null; matches: { qid: string; label: string; valor: number }[]; note: string | null };
}

export interface OutletProposal {
  slug: string;
  name: string;
  human_status: string;
  notice: string;
  method: string;
  axes: OutletAxisProposal[];
  ownership: { owners: string[]; source_url: string | null; human_group: string | null; human_verified: boolean; matches: boolean | null };
  generated_at: string;
  window_days: number;
}

/** Classificació automàtica d'un mitjà en un eix (ADR 0016). */
export interface AutoClassification {
  outlet_slug: string;
  axis: "esquerra_dreta" | "nacional";
  published_value: number | null;
  computed_value: number | null;
  status: "publicat" | "retingut" | "sense_dades";
  confidence: string;
  alert: string | null;
  sources: Record<string, { value: number; n?: number; topics?: number; hits?: number; url?: string; labels?: string[]; origin?: string }>;
  published_at: string | null;
  computed_at: string;
}
export interface AutoClassificationList { notice: string; items: AutoClassification[]; alerts: number }

/** Cercador de posicionament (`GET /api/search`, ADR 0018). */
export interface SearchAxis { value: number | null; n: number; note: string | null }
export interface SearchHeadline {
  article_id: number; title: string; url: string; published_at: string; angles: string[];
  esquerra_dreta: number | null; nacional: number | null; evidence: string; engine: string; ai_assisted: boolean;
}
export interface SearchOutlet {
  slug: string; name: string; n: number; angles: { angle: string; label: string; pct: number }[];
  indeterminate: number; pending: number; axes: { esquerra_dreta: SearchAxis; nacional: SearchAxis };
  general: { esquerra_dreta: number | null; nacional: number | null }; headlines: SearchHeadline[];
}
export interface SearchResult {
  query: string; terms: { synonyms: string[]; ai: string[] }; days: number; total: number; pending: number;
  outlets: SearchOutlet[]; map: { slug: string; name: string; esquerra_dreta: number; nacional: number; n: number }[]; notice: string;
}

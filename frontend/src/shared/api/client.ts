/** Client HTTP mínim cap al backend (proxy de Vite a /api). `npm run gen:api` genera els tipus OpenAPI. */

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, { headers: { Accept: "application/json" }, ...init });
  if (!res.ok) throw new ApiError(res.status, `${res.status} ${res.statusText} (${path})`);
  return (await res.json()) as T;
}

// --- Tipus (reflecteixen els esquemes públics del backend) ---

export interface Health {
  status: string;
  version: string;
  mode: "demo" | "live";
  ai_provider: string;
  ai_effective: string;
  counts: { outlets: number; articles: number; actors: number };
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

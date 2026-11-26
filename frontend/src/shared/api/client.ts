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

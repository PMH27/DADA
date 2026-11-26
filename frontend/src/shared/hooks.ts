import { useQuery } from "@tanstack/react-query";

import { api, type FramingConfig } from "./api/client";

export function useFramingConfig() {
  return useQuery({
    queryKey: ["framing-config"],
    queryFn: () => api<FramingConfig>("/api/framing/config"),
    staleTime: Infinity,
  });
}

/** Etiqueta d'una puntuació segons les franges de config/framing.yaml (única font de veritat). */
export function framingLabel(score: number, cfg: FramingConfig | undefined): string {
  if (!cfg) return "";
  for (const [upper, label] of cfg.bands) if (score < upper) return label;
  return cfg.bands[cfg.bands.length - 1][1];
}

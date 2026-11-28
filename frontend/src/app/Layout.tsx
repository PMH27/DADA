import { useQuery } from "@tanstack/react-query";
import { type ComponentType, Suspense, useEffect, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";

import { api, type Health } from "../shared/api/client";
import {
  IconArchive, IconBuilding, IconCapture, IconClose, IconEyeSlash, IconLayers, IconMore, IconNews, IconPlay, IconSeal,
  IconShield, IconThermometer, IconTv,
} from "../shared/ui/icons";
import { AdminKey } from "./AdminKey";

type Item = { to: string; label: string; short: string; Icon: ComponentType<{ className?: string }>; tile: string; soon?: string };

// Seccions com a la Configuració d'iOS; el color de la rajola identifica cada pantalla
const SECTIONS: { title: string; items: Item[] }[] = [
  {
    title: "Premsa",
    items: [
      { to: "/", label: "Titulars", short: "Titulars", Icon: IconNews, tile: "bg-[#007aff]" },
      { to: "/temes", label: "Temes", short: "Temes", Icon: IconLayers, tile: "bg-[#5856d6]" },
      { to: "/blindspot", label: "Blindspot Radar", short: "Blindspot", Icon: IconEyeSlash, tile: "bg-[#ff9500]" },
      { to: "/framing", label: "Termòmetre de framing", short: "Framing", Icon: IconThermometer, tile: "bg-[#ff3b30]" },
      { to: "/mitjans", label: "Mitjans i metodologia", short: "Mitjans", Icon: IconBuilding, tile: "bg-[#8e8e93]" },
      { to: "/captura", label: "Captura (navegador)", short: "Captura", Icon: IconCapture, tile: "bg-[#30b0c7]" },
    ],
  },
  {
    title: "Verificació",
    items: [
      { to: "/verificador", label: "Verificador", short: "Verificador", Icon: IconSeal, tile: "bg-[#34c759]" },
      { to: "/validador", label: "Validador URL/vídeo", short: "Validador", Icon: IconPlay, tile: "bg-[#af52de]" },
      { to: "/hemeroteca", label: "Hemeroteca", short: "Hemeroteca", Icon: IconArchive, tile: "bg-[#a2845e]" },
    ],
  },
  {
    title: "Sistema",
    items: [
      { to: "/transparencia", label: "Transparència", short: "Transparència", Icon: IconShield, tile: "bg-[#636366]" },
      { to: "/ia-local", label: "IA local · revisió", short: "IA local", Icon: IconSeal, tile: "bg-[#5ac8fa]" },
      { to: "/debat-tv", label: "Debat TV", short: "Debat TV", Icon: IconTv, tile: "bg-[#ff2d55]", soon: "Fase 3" },
    ],
  },
];
const ALL = SECTIONS.flatMap((s) => s.items);
const TABS = ["/", "/temes", "/verificador", "/validador"]; // barra de pestanyes del mòbil (la resta, a «Més»)

function Tile({ item, size = "h-7 w-7" }: { item: Item; size?: string }) {
  return (
    <span className={`flex ${size} shrink-0 items-center justify-center rounded-[7px] text-white ${item.tile}`}>
      <item.Icon className="h-[18px] w-[18px]" />
    </span>
  );
}

function StatusBar({ health }: { health: ReturnType<typeof useQuery<Health>> }) {
  if (health.isError) return <span className="text-red-700">No es pot connectar amb el backend (és engegat a :8100?).</span>;
  if (!health.data) return <span className="text-slate-500">Connectant…</span>;
  const h = health.data;
  return (
    <>
      <span
        className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold uppercase tracking-wide ${
          h.mode === "demo" ? "bg-amber-100 text-amber-800" : "bg-emerald-100 text-emerald-800"
        }`}
      >
        {h.mode}
      </span>
      {h.mode === "demo" && (
        <span className="text-slate-600">
          Dades sintètiques de demostració<span className="hidden sm:inline">: no són notícies reals.</span>
        </span>
      )}
      {!!h.sources_failing && (
        <span className="rounded-full bg-red-100 px-2.5 py-0.5 text-[11px] font-semibold text-red-800" title="Fonts amb 3 o més errors seguits (vegeu Mitjans)">
          {h.sources_failing} {h.sources_failing === 1 ? "font caiguda" : "fonts caigudes"}
        </span>
      )}
      <span className="ml-auto hidden text-slate-500 lg:inline">
        IA: {h.ai_effective}{h.ai_effective !== h.ai_provider ? ` (demanat: ${h.ai_provider})` : ""} · {h.counts.outlets} mitjans · {h.counts.articles} titulars
      </span>
    </>
  );
}

export function Layout() {
  const health = useQuery({ queryKey: ["health"], queryFn: () => api<Health>("/api/health") });
  const [moreOpen, setMoreOpen] = useState(false);
  const location = useLocation();
  useEffect(() => setMoreOpen(false), [location.pathname]); // el full «Més» es tanca en navegar

  return (
    <div className="flex min-h-screen">
      {/* Barra lateral (iPad/escriptori) */}
      <aside className="material hairline-r sticky top-0 hidden h-screen w-64 shrink-0 overflow-y-auto px-3 pb-6 pt-5 md:block">
        <div className="mb-5 px-2">
          <div className="text-[28px] font-bold leading-none tracking-tight">DADA</div>
          <div className="mt-1 text-xs leading-snug text-slate-500">Detector d'Afirmacions, Debats i Actualitat</div>
        </div>
        <nav aria-label="Navegació principal" className="flex flex-col gap-5 text-[15px]">
          {SECTIONS.map((section) => (
            <div key={section.title}>
              <div className="mb-1 px-2 text-[11px] font-semibold uppercase tracking-wide text-slate-500">{section.title}</div>
              <div className="flex flex-col gap-0.5">
                {section.items.map((item) => (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    end={item.to === "/"}
                    className={({ isActive }) =>
                      `flex items-center gap-3 rounded-[10px] px-2 py-1.5 transition-colors ${
                        isActive ? "bg-[var(--color-accent)] text-white" : "text-slate-900 hover:bg-slate-100"
                      }`
                    }
                  >
                    <Tile item={item} />
                    <span className="flex-1 truncate">{item.label}</span>
                    {item.soon && <span className="text-[10px] uppercase opacity-60">{item.soon}</span>}
                  </NavLink>
                ))}
              </div>
            </div>
          ))}
        </nav>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="material hairline-b sticky top-0 z-20 flex flex-wrap items-center gap-x-3 gap-y-2 px-4 py-2.5 text-xs md:px-8">
          <span className="text-lg font-bold tracking-tight md:hidden">DADA</span>
          <StatusBar health={health} />
          <AdminKey />
        </header>
        <main className="mx-auto w-full min-w-0 max-w-6xl flex-1 px-4 pb-28 pt-6 md:px-8 md:pb-10">
          <Suspense fallback={<p className="text-slate-500">Carregant…</p>}>
            <Outlet />
          </Suspense>
        </main>
      </div>

      {/* Barra de pestanyes (mòbil) */}
      <nav aria-label="Pestanyes" className="material hairline-t fixed inset-x-0 bottom-0 z-30 flex justify-around px-2 pb-[max(env(safe-area-inset-bottom),0.5rem)] pt-1.5 md:hidden">
        {TABS.map((to) => {
          const item = ALL.find((i) => i.to === to)!;
          return (
            <NavLink
              key={to}
              to={to}
              end={to === "/"}
              className={({ isActive }) => `flex w-16 flex-col items-center gap-0.5 text-[10px] font-medium ${isActive ? "text-[var(--color-accent)]" : "text-slate-500"}`}
            >
              <item.Icon className="h-6 w-6" />
              {item.short}
            </NavLink>
          );
        })}
        <button
          type="button"
          onClick={() => setMoreOpen(true)}
          className={`flex w-16 flex-col items-center gap-0.5 text-[10px] font-medium ${moreOpen ? "text-[var(--color-accent)]" : "text-slate-500"}`}
          aria-haspopup="dialog"
        >
          <IconMore className="h-6 w-6" />
          Més
        </button>
      </nav>

      {/* Full «Més» (mòbil) */}
      {moreOpen && (
        <div className="fixed inset-0 z-40 md:hidden" role="dialog" aria-modal="true" aria-label="Més pantalles">
          <button type="button" aria-label="Tanca" className="absolute inset-0 bg-black/30" onClick={() => setMoreOpen(false)} />
          <div className="absolute inset-x-0 bottom-0 max-h-[80vh] overflow-y-auto rounded-t-[22px] bg-slate-50 px-4 pb-[max(env(safe-area-inset-bottom),1rem)] pt-2">
            <div className="mx-auto mb-3 h-1.5 w-10 rounded-full bg-slate-300" />
            <div className="mb-3 flex items-center justify-between">
              <span className="text-lg font-bold">Més</span>
              <button type="button" onClick={() => setMoreOpen(false)} className="rounded-full bg-slate-200 p-1.5 text-slate-600" aria-label="Tanca">
                <IconClose className="h-4 w-4" />
              </button>
            </div>
            {SECTIONS.map((section) => (
              <div key={section.title} className="mb-4">
                <div className="mb-1.5 px-4 text-[12px] uppercase tracking-wide text-slate-500">{section.title}</div>
                <div className="overflow-hidden rounded-[12px] bg-white">
                  {section.items.map((item, i) => (
                    <NavLink key={item.to} to={item.to} end={item.to === "/"} className={`flex items-center gap-3 px-4 py-2.5 text-[16px] ${i ? "hairline-t" : ""}`}>
                      <Tile item={item} />
                      <span className="flex-1">{item.label}</span>
                      {item.soon && <span className="text-xs text-slate-400">{item.soon}</span>}
                    </NavLink>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

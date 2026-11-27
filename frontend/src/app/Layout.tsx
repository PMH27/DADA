import { useQuery } from "@tanstack/react-query";
import { Suspense } from "react";
import { NavLink, Outlet } from "react-router-dom";

import { api, type Health } from "../shared/api/client";
import { AdminKey } from "./AdminKey";

const NAV: { to: string; label: string; soon?: string }[] = [
  { to: "/", label: "Titulars" },
  { to: "/mitjans", label: "Mitjans i metodologia" },
  { to: "/captura", label: "Captura (navegador)" },
  { to: "/temes", label: "Temes" },
  { to: "/blindspot", label: "Blindspot Radar" },
  { to: "/framing", label: "Termòmetre de framing" },
  { to: "/verificador", label: "Verificador" },
  { to: "/hemeroteca", label: "Hemeroteca" },
  { to: "/transparencia", label: "Transparència" },
  { to: "/validador", label: "Validador URL/vídeo" },
  { to: "/debat-tv", label: "Debat TV", soon: "Fase 3" },
];

export function Layout() {
  const health = useQuery({ queryKey: ["health"], queryFn: () => api<Health>("/api/health") });

  return (
    <div className="flex min-h-screen">
      <aside className="w-60 shrink-0 border-r border-slate-200 bg-white p-4">
        <div className="mb-6">
          <div className="text-2xl font-black tracking-tight">DADA</div>
          <div className="text-xs text-slate-500">Detector d'Afirmacions, Debats i Actualitat</div>
        </div>
        <nav className="flex flex-col gap-1 text-sm">
          {NAV.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.to === "/"}
              className={({ isActive }) =>
                `flex items-center justify-between rounded px-3 py-2 ${
                  isActive ? "bg-slate-900 text-white" : "text-slate-700 hover:bg-slate-100"
                }`
              }
            >
              <span>{item.label}</span>
              {item.soon && <span className="text-[10px] uppercase opacity-60">{item.soon}</span>}
            </NavLink>
          ))}
        </nav>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex items-center gap-3 border-b border-slate-200 bg-white px-6 py-3 text-xs">
          {health.data ? (
            <>
              <span
                className={`rounded px-2 py-0.5 font-semibold uppercase ${
                  health.data.mode === "demo" ? "bg-amber-100 text-amber-800" : "bg-emerald-100 text-emerald-800"
                }`}
              >
                {health.data.mode}
              </span>
              {health.data.mode === "demo" && (
                <span className="text-slate-600">Dades sintètiques de demostració: no són notícies reals.</span>
              )}
              <span className="ml-auto text-slate-500">
                IA: {health.data.ai_effective}{health.data.ai_effective !== health.data.ai_provider ? ` (demanat: ${health.data.ai_provider})` : ""} · {health.data.counts.outlets} mitjans · {health.data.counts.articles} titulars
              </span>
            </>
          ) : health.isError ? (
            <span className="text-red-700">No es pot connectar amb el backend (és engegat a :8100?).</span>
          ) : (
            <span className="text-slate-500">Connectant…</span>
          )}
          <AdminKey />
        </header>
        <main className="min-w-0 flex-1 p-6">
          <Suspense fallback={<p className="text-slate-500">Carregant…</p>}>
            <Outlet />
          </Suspense>
        </main>
      </div>
    </div>
  );
}

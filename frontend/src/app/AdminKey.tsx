import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { getAdminToken, setAdminToken } from "../shared/api/base";
import { api, type Capabilities } from "../shared/api/client";

/**
 * Accés d'administració (ADR 0011). Només apareix si el servidor té `ADMIN_TOKEN`. El token es desa a `sessionStorage` (es perd en tancar la pestanya)
 * i s'envia només a l'API, a la capçalera `Authorization`. Obre: purga, revisió de contradiccions, registre d'IA, captura i, si el servidor ho
 * permet, la descàrrega d'URL del validador.
 */
export function AdminKey() {
  const qc = useQueryClient();
  const caps = useQuery({ queryKey: ["capabilities"], queryFn: () => api<Capabilities>("/api/system/capabilities"), retry: false });
  const [value, setValue] = useState("");

  if (!caps.data?.admin_configured) return null;

  const refresh = () => qc.invalidateQueries(); // tot el que depenia de l'accés es torna a demanar

  if (caps.data.admin) {
    return (
      <span className="ml-3 flex items-center gap-2">
        <span className="rounded bg-violet-100 px-2 py-0.5 font-semibold text-violet-800">Administració</span>
        <button
          className="underline"
          onClick={() => { setAdminToken(null); setValue(""); refresh(); }}
        >
          Surt
        </button>
      </span>
    );
  }

  const rejected = Boolean(getAdminToken());
  return (
    <form
      className="ml-3 flex items-center gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        if (!value.trim()) return;
        setAdminToken(value);
        setValue("");
        refresh();
      }}
    >
      <label htmlFor="admin-token" className="sr-only">Token d'administració</label>
      <input
        id="admin-token" type="password" autoComplete="off" placeholder="Token d'administració" value={value}
        onChange={(e) => setValue(e.target.value)} className="w-40 rounded border border-slate-300 px-2 py-1"
      />
      <button type="submit" className="rounded border border-slate-300 px-2 py-1 font-semibold">Entra</button>
      {rejected && <span role="alert" className="text-red-700">Token no vàlid</span>}
    </form>
  );
}

import { CartesianGrid, LabelList, ReferenceLine, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis, ZAxis } from "recharts";

import type { SearchResult } from "../../shared/api/client";

const fmt = (v: number) => (v > 0 ? `+${v}` : String(v));

/** Mapa de dos eixos (esquerra–dreta × centralisme–sobiranisme) dels mitjans per a aquest tema, amb una taula equivalent. */
export function PositionMap({ points }: { points: SearchResult["map"] }) {
  if (!points.length) {
    return <p className="rounded-[12px] bg-white p-4 text-sm text-slate-500">Encara no hi ha prou titulars analitzats per la IA per situar cap mitjà al mapa.</p>;
  }
  return (
    <figure className="rounded-[14px] bg-white p-3" data-testid="position-map">
      <div className="h-80 w-full" aria-hidden="true">
        <ResponsiveContainer>
          <ScatterChart margin={{ top: 16, right: 24, bottom: 24, left: 8 }}>
            <CartesianGrid strokeDasharray="3 3" />
            <XAxis type="number" dataKey="esquerra_dreta" domain={[-3, 3]} ticks={[-3, -2, -1, 0, 1, 2, 3]} tickFormatter={fmt}
              label={{ value: "esquerra ← → dreta", position: "insideBottom", offset: -12, fontSize: 12 }} />
            <YAxis type="number" dataKey="nacional" domain={[-3, 3]} ticks={[-3, -2, -1, 0, 1, 2, 3]} tickFormatter={fmt}
              label={{ value: "centralisme ↓ ↑ sobiranisme", angle: -90, position: "insideLeft", fontSize: 12 }} />
            <ZAxis type="number" dataKey="n" range={[60, 400]} />
            <ReferenceLine x={0} stroke="#94a3b8" />
            <ReferenceLine y={0} stroke="#94a3b8" />
            <Tooltip formatter={(v) => (typeof v === "number" ? fmt(v) : String(v))} />
            <Scatter data={points} fill="#007aff" fillOpacity={0.75}>
              <LabelList dataKey="name" position="top" fontSize={11} />
            </Scatter>
          </ScatterChart>
        </ResponsiveContainer>
      </div>
      <table className="mt-2 w-full text-left text-xs">
        <caption className="sr-only">Posició aproximada de cada mitjà en aquest tema</caption>
        <thead><tr className="text-slate-500"><th className="py-1">Mitjà</th><th>Esquerra–dreta</th><th>Nacional</th><th>Titulars analitzats</th></tr></thead>
        <tbody>
          {points.map((p) => (
            <tr key={p.slug} className="hairline-t"><td className="py-1">{p.name}</td><td>{fmt(p.esquerra_dreta)}</td><td>{fmt(p.nacional)}</td><td>{p.n}</td></tr>
          ))}
        </tbody>
      </table>
    </figure>
  );
}

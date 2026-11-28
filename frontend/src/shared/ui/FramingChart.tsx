import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import type { FramingConfig } from "../api/client";

export interface FramingRow {
  name: string;
  clickbait: number | null; // 0..1
  evaluative: number | null;
  emotional: number | null;
  score: number | null;
}

const COLORS = { clickbait: "#ff9500", evaluative: "#af52de", emotional: "#ff3b30" }; // colors del sistema (iOS)

/** Barres apilades: contribució de cada component a la puntuació de framing (0-100) per mitjà. */
export function FramingChart({ rows, config }: { rows: FramingRow[]; config: FramingConfig }) {
  const w = config.weights;
  const total = w.clickbait + w.evaluative + w.emotional || 1;
  const data = rows.map((r) => ({
    name: r.name,
    Clickbait: +((100 * w.clickbait * (r.clickbait ?? 0)) / total).toFixed(1),
    Valoratiu: +((100 * w.evaluative * (r.evaluative ?? 0)) / total).toFixed(1),
    Emocional: +((100 * w.emotional * (r.emotional ?? 0)) / total).toFixed(1),
    score: r.score ?? 0,
  }));
  const height = Math.max(160, data.length * 30 + 60);
  return (
    <div style={{ height }} role="img" aria-label="Termòmetre de framing per mitjà">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} layout="vertical" margin={{ left: 8, right: 24, top: 4, bottom: 4 }}>
          <CartesianGrid strokeDasharray="3 3" horizontal={false} />
          <XAxis type="number" domain={[0, 100]} tick={{ fontSize: 11 }} />
          <YAxis type="category" dataKey="name" width={150} tick={{ fontSize: 12 }} interval={0} />
          <Tooltip
            formatter={(v, name) => [`${v} punts`, name]}
            labelFormatter={(l, p) => `${l} · puntuació ${p?.[0]?.payload?.score ?? 0}`}
          />
          <Legend wrapperStyle={{ fontSize: 12 }} />
          <Bar dataKey="Clickbait" stackId="a" fill={COLORS.clickbait} isAnimationActive={false} />
          <Bar dataKey="Valoratiu" stackId="a" fill={COLORS.evaluative} isAnimationActive={false} />
          <Bar dataKey="Emocional" stackId="a" fill={COLORS.emotional} isAnimationActive={false} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

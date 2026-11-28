import { AXIS_LABEL, type AxisCoverage, type BlindspotRef } from "../api/client";

/** Colors per banda: extrem A / centre / extrem B (neutres, sense connotació de partit). */
const BAND_COLOR = ["#5856d6", "#8e8e93", "#ff9500"]; // colors del sistema (iOS): índigo, gris, taronja

/** Barres de cobertura per eix: % dels mitjans de cada banda (amb dades) que cobreixen el tema. */
export function CoverageBars({
  coverage,
  blindspots = [],
  compact = false,
}: {
  coverage: AxisCoverage[];
  blindspots?: BlindspotRef[];
  compact?: boolean;
}) {
  return (
    <div className={compact ? "space-y-2" : "space-y-4"}>
      {coverage.map((ax) => (
        <div key={ax.axis}>
          <div className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-slate-500">
            {AXIS_LABEL[ax.axis] ?? ax.axis}
          </div>
          <div className="space-y-1">
            {ax.bands.map((b, i) => {
              const flagged = blindspots.some(
                (x) => x.axis === ax.axis && (x.covering_band === b.id || x.ignoring_band === b.id),
              );
              const pct = Math.round((b.pct ?? 0) * 100);
              return (
                <div
                  key={b.id}
                  className="flex items-center gap-2 text-xs"
                  title={
                    `${b.label}: cobreixen ${b.covering_outlets.join(", ") || "cap mitjà"}` +
                    (b.missing_outlets.length ? ` · no ho cobreixen: ${b.missing_outlets.join(", ")}` : "")
                  }
                >
                  <span className={`shrink-0 truncate text-slate-600 ${compact ? "w-36" : "w-52"}`}>{b.label}</span>
                  <div className="h-2.5 flex-1 rounded bg-slate-100">
                    <div
                      className="h-2.5 rounded"
                      style={{ width: `${pct}%`, backgroundColor: BAND_COLOR[i % 3] }}
                    />
                  </div>
                  <span className={`w-24 shrink-0 whitespace-nowrap text-right tabular-nums ${flagged ? "font-bold text-red-700" : "text-slate-500"}`}>
                    {b.total === 0 ? "—" : `${pct}% · ${b.covering}/${b.total}`}
                  </span>
                </div>
              );
            })}
          </div>
        </div>
      ))}
    </div>
  );
}

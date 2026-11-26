export function Placeholder({ title, note, phase }: { title: string; note: string; phase: string }) {
  return (
    <div className="max-w-xl rounded-lg border border-dashed border-slate-300 bg-white p-8">
      <h1 className="text-xl font-bold">{title}</h1>
      <p className="mt-2 text-slate-600">{note}</p>
      {phase && <p className="mt-4 text-xs uppercase tracking-wide text-slate-400">Pendent · {phase}</p>}
    </div>
  );
}

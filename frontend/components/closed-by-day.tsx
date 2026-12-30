"use client";

import { useState } from "react";
import { num } from "@/lib/format";
import { Cell, Table } from "./ui";

export interface Day {
  day: string;
  received: number;
  automatic: number;
  people: number;
}

const HEIGHT = 160;
const SERIES = [
  { key: "people", label: "Por una persona", color: "bg-people" },
  { key: "automatic", label: "Sin intervención", color: "bg-auto" },
] as const;

const label = (iso: string, long = false) =>
  new Intl.DateTimeFormat("es-ES", {
    day: "numeric",
    month: "short",
    ...(long && { weekday: "long" }),
    timeZone: "UTC",
  }).format(new Date(`${iso}T00:00:00Z`));

/** El menor paso redondo con el que caben los datos en cuatro divisiones o menos. */
function scale(max: number) {
  let step = 1;
  for (const next of [2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 5000]) {
    if (max <= step * 4) break;
    step = next;
  }
  const top = Math.max(step, Math.ceil(max / step) * step);
  return Array.from({ length: top / step + 1 }, (_, i) => i * step);
}

/** Expedientes cerrados cada día, según quién los decidió. */
export function ClosedByDay({ days }: { days: Day[] }) {
  const [over, setOver] = useState<number | null>(null);
  const ticks = scale(Math.max(...days.map((d) => d.automatic + d.people)));
  const top = ticks[ticks.length - 1];
  const every = Math.ceil(days.length / 6);
  const shown = over === null ? null : days[over];

  return (
    <div className="px-4 py-3">
      <ul className="mb-3 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted">
        {[...SERIES].reverse().map((s) => (
          <li key={s.key} className="flex items-center gap-1.5">
            <span className={`size-2.5 rounded-sm ${s.color}`} />
            {s.label}
          </li>
        ))}
      </ul>
      <div className="flex gap-2">
        <div className="relative w-7 shrink-0 text-right text-xs text-muted" style={{ height: HEIGHT }} aria-hidden>
          {ticks.map((t) => (
            <span key={t} className="absolute right-0 translate-y-1/2" style={{ bottom: `${(t / top) * 100}%` }}>
              {num(t)}
            </span>
          ))}
        </div>
        <div className="relative min-w-0 flex-1" onMouseLeave={() => setOver(null)}>
          <div className="relative" style={{ height: HEIGHT }} aria-hidden>
            {ticks.map((t) => (
              <span key={t} className="absolute inset-x-0 border-t border-line" style={{ bottom: `${(t / top) * 100}%` }} />
            ))}
            <div className="absolute inset-0 flex">
              {days.map((d, i) => (
                <div
                  key={d.day}
                  onMouseEnter={() => setOver(i)}
                  onClick={() => setOver(i)}
                  className={`flex min-w-0 flex-1 flex-col items-center justify-end gap-0.5 px-px ${over === i ? "bg-canvas" : ""}`}
                >
                  {SERIES.filter((s) => d[s.key] > 0).map((s, n) => (
                    <span
                      key={s.key}
                      className={`w-full max-w-6 ${s.color} ${n === 0 ? "rounded-t" : ""}`}
                      style={{ height: `calc(${(d[s.key] / top) * 100}% - ${n === 0 ? 0 : 2}px)` }}
                    />
                  ))}
                </div>
              ))}
            </div>
          </div>
          <div className="mt-1 flex text-xs text-muted" aria-hidden>
            {days.map((d, i) => (
              <span key={d.day} className="flex min-w-0 flex-1 justify-center whitespace-nowrap">
                {(days.length - 1 - i) % every === 0 ? label(d.day) : ""}
              </span>
            ))}
          </div>
          {shown && over !== null && (
            <div
              className={`pointer-events-none absolute top-0 z-10 rounded-md border border-line bg-surface px-3 py-2 text-xs shadow-lg ${
                over < days.length / 2 ? "" : "-translate-x-full"
              }`}
              style={{ left: `${((over + (over < days.length / 2 ? 1 : 0)) / days.length) * 100}%` }}
            >
              <p className="mb-1 font-semibold whitespace-nowrap first-letter:uppercase">{label(shown.day, true)}</p>
              {[...SERIES].reverse().map((s) => (
                <p key={s.key} className="flex items-center gap-1.5 whitespace-nowrap">
                  <span className={`h-0.5 w-3 ${s.color}`} />
                  <strong>{num(shown[s.key])}</strong>
                  <span className="text-muted">{s.label.toLowerCase()}</span>
                </p>
              ))}
              <p className="mt-1 whitespace-nowrap text-muted">
                {num(shown.received)} {shown.received === 1 ? "recibido" : "recibidos"}
              </p>
            </div>
          )}
        </div>
      </div>
      <details className="mt-3 text-sm">
        <summary className="cursor-pointer text-brand">Ver como tabla</summary>
        <div className="mt-2 max-h-64 overflow-y-auto">
          <Table head={["Día", "Recibidos", "Cerrados sin intervención", "Cerrados por una persona"]}>
            {[...days].reverse().map((d) => (
              <tr key={d.day}>
                <Cell className="whitespace-nowrap">{label(d.day)}</Cell>
                <Cell>{num(d.received)}</Cell>
                <Cell>{num(d.automatic)}</Cell>
                <Cell>{num(d.people)}</Cell>
              </tr>
            ))}
          </Table>
        </div>
      </details>
    </div>
  );
}

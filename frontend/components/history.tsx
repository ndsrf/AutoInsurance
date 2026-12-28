"use client";

import Link from "next/link";
import { useState } from "react";
import { CHANNEL, EVENT, KIND, num, when, type Tone } from "@/lib/format";
import { useApi, useSession } from "@/lib/session";
import type { History, Mode, Step } from "@/lib/types";
import { Badge, Empty, ErrorNote, Panel } from "./ui";

const MODE: Record<Mode, [string, Tone]> = {
  AUTOMATIC: ["Automático", "info"],
  MANUAL: ["Persona", "warn"],
  EXTERNAL: ["Tercero", "idle"],
};
const MODES = Object.keys(MODE) as Mode[];

export function Timeline({ history, across = false }: { history: History; across?: boolean }) {
  const { users } = useSession();
  const [only, setOnly] = useState<Mode | null>(null);
  const name = (u: string) => users.find((x) => x.username === u)?.name ?? u;
  const { steps, counts, hidden_cases: hidden } = history;
  const shown = steps.filter((s) => !only || s.mode === only);

  const who = (s: Step) => {
    if (s.event === "CASE_RECEIVED") return `${s.actor}, por ${CHANNEL[s.detail] ?? s.detail}`;
    if (s.actor) return name(s.actor);
    return s.after ? `Tras la decisión de ${name(s.after)}` : null;
  };

  return (
    <Panel title="Historial">
      <div role="group" aria-label="Filtrar pasos" className="flex flex-wrap gap-2 border-b border-line px-4 py-2">
        {[null, ...MODES].map((m) => (
          <button
            key={m ?? "all"}
            type="button"
            aria-pressed={only === m}
            onClick={() => setOnly(m)}
            className={`rounded-md border px-2 py-1 text-xs font-semibold ${
              only === m ? "border-brand bg-brand-soft text-brand" : "border-line hover:bg-canvas"
            }`}
          >
            {m ? `${MODE[m][0]} (${num(counts[m])})` : `Todos (${num(steps.length)})`}
          </button>
        ))}
      </div>
      {shown.length === 0 && <Empty>No hay pasos que mostrar.</Empty>}
      <ol className="divide-y divide-line text-sm">
        {shown.map((s, i) => (
          <li key={i} className="grid grid-cols-[6.5rem_minmax(0,1fr)] gap-3 px-4 py-2">
            <div className="space-y-1 text-xs text-muted">
              <Badge tone={MODE[s.mode][1]}>{MODE[s.mode][0]}</Badge>
              <p>{s.at ? when(s.at) : "Sin fecha en el PAS"}</p>
            </div>
            <div className="min-w-0 break-words">
              <p className="font-medium">
                {EVENT[s.event] ?? s.event}
                {s.reference && ` (${s.reference})`}
              </p>
              {who(s) && <p className="text-xs text-muted">{who(s)}</p>}
              {s.detail && s.event !== "CASE_RECEIVED" && <p className="text-xs">{s.detail}</p>}
              {across && s.case_id && s.kind && (
                <p className="text-xs text-muted">
                  {KIND[s.kind]} {s.case_id}
                </p>
              )}
            </div>
          </li>
        ))}
      </ol>
      {hidden > 0 && (
        <p className="border-t border-line px-4 py-2 text-xs text-muted">
          {hidden === 1
            ? "Hay 1 expediente más que tu rol no puede ver."
            : `Hay ${num(hidden)} expedientes más que tu rol no puede ver.`}
        </p>
      )}
    </Panel>
  );
}

/** Historial de un expediente. Un siniestro y su orden de pago comparten el mismo. */
export function CaseHistory({ id, policy }: { id: string; policy: string | null }) {
  const { data, error } = useApi<History>(`/cases/${id}/history`);
  if (error) return <ErrorNote>{error}</ErrorNote>;
  if (!data) return null;
  return (
    <div className="space-y-2">
      <Timeline history={data} across={new Set(data.steps.map((s) => s.case_id)).size > 1} />
      {policy?.startsWith("POL-") && (
        <Link className="text-sm font-medium text-brand underline" href={`/policies?id=${encodeURIComponent(policy)}`}>
          Ver todo el historial de la póliza {policy}
        </Link>
      )}
    </div>
  );
}

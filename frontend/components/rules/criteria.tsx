"use client";

import { Button, Empty, Panel } from "../ui";
import { ConditionList, newCondition } from "./conditions";
import { INPUT, Labelled, NumberInput, Order } from "./inputs";
import { THEN, move, ruleText, type Fact, type Changes, type Rule, type SectionInfo, type Then } from "./model";

const NO_CHANGES: Changes = { recargo: null, franquicia: null };

export function CriteriaEditor({
  rules,
  facts,
  info,
  update,
}: {
  rules: Rule[];
  facts: Fact[];
  info: SectionInfo;
  update: (change: (rules: Rule[]) => void) => void;
}) {
  const renews = info.actions.includes("cambiar");
  const set = (i: number, change: Partial<Rule>) => update((r) => Object.assign(r[i], change));
  return (
    <Panel title="Criterios">
      {rules.length === 0 && <Empty>No hay criterios. Solo actúan los límites de las condiciones.</Empty>}
      <ol className="divide-y divide-line">
        {rules.map((r, i) => (
          <li key={i} aria-label={`Criterio ${i + 1}`} className="space-y-3 p-4">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <p className="min-w-0 flex-1 basis-60 text-sm font-semibold break-words">
                {i + 1}. {ruleText(r, facts)}
              </p>
              <Order
                what="criterio"
                index={i}
                total={rules.length}
                onMove={(by) => update((x) => move(x, i, by))}
                onRemove={() => update((x) => void x.splice(i, 1))}
              />
            </div>
            <ConditionList
              legend="Se cumplen todas"
              name={`Criterio ${i + 1}, todas`}
              value={r.si}
              facts={facts}
              onChange={(si) => set(i, { si })}
            />
            <ConditionList
              legend="Y al menos una de estas (opcional)"
              name={`Criterio ${i + 1}, alguna`}
              value={r.si_alguna}
              facts={facts}
              onChange={(si_alguna) => set(i, { si_alguna })}
            />
            <div className="grid gap-3 sm:grid-cols-[14rem_minmax(0,1fr)]">
              <Labelled label={`Resultado del criterio ${i + 1}`}>
                <select value={r.entonces} onChange={(e) => {
                    const entonces = e.target.value as Then;
                    set(i, { entonces, ...(renews && { cambios: entonces === "cambiar" ? (r.cambios ?? NO_CHANGES) : null }) });
                  }}
                   className={INPUT}>
                  {info.actions.map((a) => (
                    <option key={a} value={a}>
                      {THEN[a]}
                    </option>
                  ))}
                </select>
              </Labelled>
              <Labelled
                label={`Motivo del criterio ${i + 1}`}
                hint="Puedes usar {coincide} (la palabra encontrada), {limite} (la cifra) o el código de un dato entre llaves."
              >
                <input
                  required
                  minLength={3}
                  maxLength={200}
                  value={r.motivo}
                  onChange={(e) => set(i, { motivo: e.target.value })}
                  className={INPUT}
                />
              </Labelled>
            </div>
            {r.entonces === "cambiar" && (
              <div className="grid gap-3 sm:grid-cols-2">
                <Labelled label={`Recargo del criterio ${i + 1}`} hint="Sobre la prima con la tarifa de hoy: 0,2 es un 20 %. Vacío: ninguno.">
                  <NumberInput value={r.cambios?.recargo ?? null} onChange={(recargo) => set(i, { cambios: { ...(r.cambios ?? NO_CHANGES), recargo } })} />
                </Labelled>
                <Labelled label={`Franquicia del criterio ${i + 1} (EUR)`} hint="Si la póliza ya tiene una mayor, se queda la suya. Vacío: la de siempre.">
                  <NumberInput value={r.cambios?.franquicia ?? null} onChange={(franquicia) => set(i, { cambios: { ...(r.cambios ?? NO_CHANGES), franquicia } })} />
                </Labelled>
              </div>
            )}
            {r.id && <p className="text-xs text-muted">Código: {r.id}</p>}
          </li>
        ))}
      </ol>
      <div className="border-t border-line p-4">
        <Button
          onClick={() =>
            update((r) =>
              void r.push({ id: "", si: [newCondition(facts[0])], si_alguna: [], entonces: info.actions[info.actions.length - 1], motivo: "", ...(renews && { cambios: null }) }),
            )
          }
        >
          Añadir criterio
        </Button>
      </div>
    </Panel>
  );
}

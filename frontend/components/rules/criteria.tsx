"use client";

import { Button, Empty, Panel } from "../ui";
import { ConditionList, newCondition } from "./conditions";
import { INPUT, Labelled, Order } from "./inputs";
import { THEN, move, ruleText, type Fact, type Rule, type SectionInfo, type Then } from "./model";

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
                <select value={r.entonces} onChange={(e) => set(i, { entonces: e.target.value as Then })} className={INPUT}>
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
            {r.id && <p className="text-xs text-muted">Código: {r.id}</p>}
          </li>
        ))}
      </ol>
      <div className="border-t border-line p-4">
        <Button
          onClick={() =>
            update((r) =>
              void r.push({ id: "", si: [newCondition(facts[0])], si_alguna: [], entonces: info.actions[info.actions.length - 1], motivo: "" }),
            )
          }
        >
          Añadir criterio
        </Button>
      </div>
    </Panel>
  );
}

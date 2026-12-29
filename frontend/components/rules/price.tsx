"use client";

import type { ReactNode } from "react";
import { Button, Panel } from "../ui";
import { INPUT, Labelled, NumberInput, Order } from "./inputs";
import { isNumeric, move, type Fact, type Price, type Step } from "./model";

type Kind = "fijo" | "tasa_por_mil" | "factor";
type Way = "valores" | "tramos" | "por_cada_uno" | "directo";

const WAY: Record<Way, string> = {
  valores: "Tabla de valores",
  tramos: "Tramos",
  por_cada_uno: "Un recargo por cada uno",
  directo: "El propio dato",
};
const kindOf = (s: Step): Kind => (s.tasa_por_mil !== null ? "tasa_por_mil" : s.factor !== null ? "factor" : "fijo");
const wayOf = (s: Step): Way =>
  s.valores ? "valores" : s.tramos ? "tramos" : s.por_cada_uno !== null || s.factor !== null ? "por_cada_uno" : "directo";
const waysFor = (kind: Kind, fact: Fact): Way[] =>
  !isNumeric(fact.type) ? ["valores"] : kind === "tasa_por_mil" ? ["tramos", "directo"] : ["tramos", "por_cada_uno"];
const optionsOf = (f?: Fact) => (f?.type === "si_no" ? ["sí", "no"] : (f?.options ?? []));

/** Deja en el paso solo lo que corresponde a su clase, su dato y su forma. */
function shaped(s: Step, kind: Kind, fact: Fact | undefined, way?: Way): Step {
  const empty = { ...s, fijo: null, tasa_por_mil: null, factor: null, valores: null, tramos: null, por_cada_uno: null, resto: null };
  if (kind === "fijo" || !fact) return { ...empty, fijo: s.fijo ?? 1, si_no_consta: null };
  const ways = waysFor(kind, fact);
  const chosen = way && ways.includes(way) ? way : ways[0];
  const options = optionsOf(fact);
  return {
    ...empty,
    [kind]: fact.name,
    valores:
      chosen === "valores"
        ? options.length
          ? options.map((es) => ({ es, vale: s.valores?.find((v) => v.es === es)?.vale ?? 1 }))
          : (s.valores ?? [{ es: "", vale: null }])
        : null,
    tramos: chosen === "tramos" ? (s.tramos ?? [{ menor_que: null, vale: 1 }]) : null,
    por_cada_uno: chosen === "por_cada_uno" ? (s.por_cada_uno ?? 0.1) : null,
    resto: chosen === "tramos" ? (s.resto ?? 1) : chosen === "valores" ? s.resto : null,
  };
}

export function PriceEditor({
  price,
  facts,
  bases,
  update,
}: {
  price: Price;
  facts: Fact[];
  /** En un Ramo configurable, los importes entre los que se elige la base. */
  bases?: { name: string; label: string }[];
  update: (change: (p: Price) => void) => void;
}) {
  const usable = facts.filter((f) => f.name !== "prima" && f.name !== price.base);
  const base = facts.find((f) => f.name === price.base)?.label ?? price.base;
  const number = (label: string, value: number | null, set: (v: number | null) => void, hint?: string) => (
    <Labelled label={label} hint={hint}>
      <NumberInput required value={value} onChange={set} />
    </Labelled>
  );
  return (
    <Panel title="Prima">
      <p className="border-b border-line px-4 py-2 text-sm text-muted">
        Prima = {base.toLowerCase()} × todos los pasos, en orden, con un mínimo.
      </p>
      {bases && (
        <div className="border-b border-line p-4">
          <Labelled label="Importe que multiplica la tarifa" hint="Un importe de la solicitud que siempre conste.">
            <select value={price.base} onChange={(e) => update((p) => void (p.base = e.target.value))} className={INPUT}>
              {!bases.some((b) => b.name === price.base) && <option value={price.base}>Elige un importe</option>}
              {bases.map((b) => (
                <option key={b.name} value={b.name}>
                  {b.label}
                </option>
              ))}
            </select>
          </Labelled>
        </div>
      )}
      <ol className="divide-y divide-line">
        {price.pasos.map((s, i) => (
          <li key={i} aria-label={`Paso ${i + 1}`} className="space-y-3 p-4">
            <StepEditor
              step={s}
              index={i}
              facts={usable}
              onChange={(next) => update((p) => void (p.pasos[i] = next))}
              order={
                <Order
                  what="paso"
                  index={i}
                  total={price.pasos.length}
                  onMove={(by) => update((p) => move(p.pasos, i, by))}
                  onRemove={() => update((p) => void p.pasos.splice(i, 1))}
                />
              }
            />
          </li>
        ))}
      </ol>
      <div className="space-y-3 border-t border-line p-4">
        <Button
          onClick={() =>
            update((p) =>
              void p.pasos.push({ nombre: "", fijo: 1, tasa_por_mil: null, factor: null, valores: null, tramos: null, por_cada_uno: null, resto: null, si_no_consta: null, decimales: null }),
            )
          }
        >
          Añadir paso
        </Button>
        <div className="grid items-start gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {number("Prima mínima (EUR)", price.prima_minima, (v) => update((p) => void (p.prima_minima = v)))}
          {number(
            "Recargo por cobertura añadida",
            price.recargo_por_cobertura,
            (v) => update((p) => void (p.recargo_por_cobertura = v)),
            "Proporción: 0,06 es un 6 %.",
          )}
          {number("Perfil medio desde", price.perfil.medio_desde, (v) => update((p) => void (p.perfil.medio_desde = v)))}
          {number("Perfil alto desde", price.perfil.alto_desde, (v) => update((p) => void (p.perfil.alto_desde = v)))}
        </div>
      </div>
    </Panel>
  );
}

function StepEditor({
  step: s,
  index,
  facts,
  onChange,
  order,
}: {
  step: Step;
  index: number;
  facts: Fact[];
  onChange: (s: Step) => void;
  order: ReactNode;
}) {
  const kind = kindOf(s);
  const way = wayOf(s);
  const fact = facts.find((f) => f.name === (s.tasa_por_mil ?? s.factor));
  const name = s.nombre || `Paso ${index + 1}`;
  const options = optionsOf(fact);
  const pickKind = (k: Kind) => onChange(shaped(s, k, fact ?? facts[0]));
  const band = (j: number, change: Partial<NonNullable<Step["tramos"]>[number]>) =>
    onChange({ ...s, tramos: s.tramos!.map((b, x) => (x === j ? { ...b, ...change } : b)) });
  const value = (j: number, change: Partial<NonNullable<Step["valores"]>[number]>) =>
    onChange({ ...s, valores: s.valores!.map((b, x) => (x === j ? { ...b, ...change } : b)) });

  return (
    <>
      <div className="flex flex-wrap items-end gap-2">
        <Labelled label={`Nombre del paso ${index + 1}`} className="flex-1 basis-48">
          <input required maxLength={80} value={s.nombre} onChange={(e) => onChange({ ...s, nombre: e.target.value })} className={INPUT} />
        </Labelled>
        {order}
      </div>
      <div className="grid gap-3 sm:grid-cols-3">
        <Labelled label={`Clase del paso ${index + 1}`}>
          <select value={kind} onChange={(e) => pickKind(e.target.value as Kind)} className={INPUT}>
            <option value="fijo">Fijo</option>
            <option value="tasa_por_mil">Tasa por mil según un dato</option>
            <option value="factor">Factor según un dato</option>
          </select>
        </Labelled>
        {kind === "fijo" ? (
          <Labelled label={`Factor fijo del paso ${index + 1}`}>
            <NumberInput required value={s.fijo} onChange={(fijo) => onChange({ ...s, fijo })} />
          </Labelled>
        ) : (
          <>
            <Labelled label={`Dato del paso ${index + 1}`}>
              <select
                value={fact?.name ?? ""}
                onChange={(e) =>
                  onChange(shaped({ ...s, valores: null, tramos: null }, kind, facts.find((f) => f.name === e.target.value)))
                }
                className={INPUT}
              >
                {!fact && <option value="">Elige un dato</option>}
                {facts.map((f) => (
                  <option key={f.name} value={f.name}>
                    {f.label}
                  </option>
                ))}
              </select>
            </Labelled>
            {fact && (
              <Labelled label={`Forma del paso ${index + 1}`}>
                <select value={way} onChange={(e) => onChange(shaped(s, kind, fact, e.target.value as Way))} className={INPUT}>
                  {waysFor(kind, fact).map((w) => (
                    <option key={w} value={w}>
                      {WAY[w]}
                    </option>
                  ))}
                </select>
              </Labelled>
            )}
          </>
        )}
      </div>

      {s.valores && (
        <fieldset className="space-y-2">
          <legend className="mb-1 text-sm text-muted">
            Valores{options.length ? "" : " (gana el primero que aparece en el texto)"}
          </legend>
          {s.valores.map((v, j) => (
            <div key={j} className="flex flex-wrap items-center gap-2">
              {options.length ? (
                <select aria-label={`${name}: texto ${j + 1}`} value={v.es} onChange={(e) => value(j, { es: e.target.value })} className={`${INPUT} flex-1 basis-32`}>
                  {options.map((o) => (
                    <option key={o}>{o}</option>
                  ))}
                </select>
              ) : (
                <input aria-label={`${name}: texto ${j + 1}`} required value={v.es} onChange={(e) => value(j, { es: e.target.value })} className={`${INPUT} flex-1 basis-32`} />
              )}
              <NumberInput required aria-label={`${name}: vale para ${v.es || j + 1}`} value={v.vale} onChange={(vale) => value(j, { vale })} className="w-24!" />
              <Order
                what={`valor de ${name}`}
                index={j}
                total={s.valores!.length}
                onMove={(by) => {
                  const valores = [...s.valores!];
                  move(valores, j, by);
                  onChange({ ...s, valores });
                }}
                onRemove={() => onChange({ ...s, valores: s.valores!.filter((_, x) => x !== j) })}
              />
            </div>
          ))}
          <Button aria-label={`Añadir valor a ${name}`} onClick={() => onChange({ ...s, valores: [...s.valores!, { es: options.find((o) => !s.valores!.some((v) => v.es === o)) ?? "", vale: null }] })}>
            Añadir valor
          </Button>
        </fieldset>
      )}

      {s.tramos && (
        <fieldset className="space-y-2">
          <legend className="mb-1 text-sm text-muted">Tramos, de menor a mayor</legend>
          {s.tramos.map((b, j) => (
            <div key={j} className="flex flex-wrap items-center gap-2 text-sm">
              <span>Menor que</span>
              <NumberInput required aria-label={`${name}: tramo ${j + 1}, menor que`} value={b.menor_que} onChange={(menor_que) => band(j, { menor_que })} className="w-28!" />
              <span>vale</span>
              <NumberInput required aria-label={`${name}: tramo ${j + 1}, vale`} value={b.vale} onChange={(vale) => band(j, { vale })} className="w-24!" />
              <Order what={`tramo de ${name}`} index={j} total={s.tramos!.length} onRemove={() => onChange({ ...s, tramos: s.tramos!.filter((_, x) => x !== j) })} />
            </div>
          ))}
          <Button aria-label={`Añadir tramo a ${name}`} onClick={() => onChange({ ...s, tramos: [...s.tramos!, { menor_que: null, vale: null }] })}>
            Añadir tramo
          </Button>
        </fieldset>
      )}

      {kind !== "fijo" && (
        <div className="grid items-start gap-3 sm:grid-cols-3">
          {s.por_cada_uno !== null && way === "por_cada_uno" && (
            <Labelled label={`${name}: recargo por cada uno`} hint="0,12 suma un 12 % por cada uno.">
              <NumberInput required value={s.por_cada_uno} onChange={(v) => onChange({ ...s, por_cada_uno: v ?? 0 })} />
            </Labelled>
          )}
          {(s.valores || s.tramos) && (
            <Labelled label={`${name}: resto`} hint={s.tramos ? "Lo que supera el último tramo." : "Opcional: cualquier otro valor."}>
              <NumberInput required={!!s.tramos} value={s.resto} onChange={(resto) => onChange({ ...s, resto })} />
            </Labelled>
          )}
          <Labelled label={`${name}: si no consta`} hint="Opcional. Valor provisional: lo ve una persona.">
            <NumberInput value={s.si_no_consta} onChange={(si_no_consta) => onChange({ ...s, si_no_consta })} />
          </Labelled>
        </div>
      )}
    </>
  );
}

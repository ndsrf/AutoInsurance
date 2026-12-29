"use client";

import { Button } from "../ui";
import { INPUT, ListInput, NumberInput, Order } from "./inputs";
import { OPERATOR, OPERATORS_FOR, isNumeric, type Condition, type Fact, type Operator } from "./model";

export function newCondition(fact: Fact): Condition {
  const op = OPERATORS_FOR[fact.type][0];
  const valor = isNumeric(fact.type)
    ? null
    : fact.type === "si_no"
      ? true
      : fact.type === "opcion"
        ? (fact.options[0] ?? "")
        : [];
  return { dato: fact.name, op, valor };
}

/** Desplegables de dato y operador, y el valor según el tipo del dato. */
function ConditionRow({
  name,
  value: c,
  facts,
  onChange,
}: {
  name: string;
  value: Condition;
  facts: Fact[];
  onChange: (c: Condition) => void;
}) {
  const fact = facts.find((f) => f.name === c.dato);
  const type = fact?.type ?? "texto";
  const label = `${name}: valor`;

  const operator = (op: Operator) => {
    let valor = c.valor;
    if (op === "en" && !Array.isArray(valor)) valor = valor ? [String(valor)] : [];
    if (op !== "en" && type === "opcion" && Array.isArray(valor)) valor = valor[0] ?? fact?.options[0] ?? "";
    onChange({ ...c, op, valor });
  };

  return (
    <div className="grid min-w-0 flex-1 gap-2 sm:grid-cols-[minmax(0,1fr)_10rem_minmax(0,1.4fr)]">
      <select
        aria-label={`${name}: dato`}
        value={c.dato}
        onChange={(e) => onChange(newCondition(facts.find((f) => f.name === e.target.value)!))}
        className={INPUT}
      >
        {!fact && <option value={c.dato}>{c.dato} (no existe)</option>}
        {facts.map((f) => (
          <option key={f.name} value={f.name}>
            {f.label}
          </option>
        ))}
      </select>
      <select
        aria-label={`${name}: operador`}
        value={c.op}
        onChange={(e) => operator(e.target.value as Operator)}
        className={INPUT}
      >
        {OPERATORS_FOR[type].map((op) => (
          <option key={op} value={op}>
            {OPERATOR[op]}
          </option>
        ))}
      </select>
      {isNumeric(type) ? (
        <NumberInput
          required
          aria-label={label}
          value={typeof c.valor === "number" ? c.valor : null}
          onChange={(valor) => onChange({ ...c, valor })}
        />
      ) : type === "si_no" ? (
        <select
          aria-label={label}
          value={c.valor ? "sí" : "no"}
          onChange={(e) => onChange({ ...c, valor: e.target.value === "sí" })}
          className={INPUT}
        >
          <option value="sí">Sí</option>
          <option value="no">No</option>
        </select>
      ) : type === "opcion" && c.op === "en" ? (
        <div role="group" aria-label={label} className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
          {fact!.options.map((o) => {
            const chosen = Array.isArray(c.valor) ? c.valor : [];
            return (
              <label key={o} className="flex items-center gap-1.5">
                <input
                  type="checkbox"
                  className="accent-brand"
                  checked={chosen.includes(o)}
                  onChange={(e) =>
                    onChange({ ...c, valor: e.target.checked ? [...chosen, o] : chosen.filter((x) => x !== o) })
                  }
                />
                {o}
              </label>
            );
          })}
        </div>
      ) : type === "opcion" ? (
        <select
          aria-label={label}
          value={String(c.valor)}
          onChange={(e) => onChange({ ...c, valor: e.target.value })}
          className={INPUT}
        >
          {fact!.options.map((o) => (
            <option key={o}>{o}</option>
          ))}
        </select>
      ) : (
        <ListInput
          required
          aria-label={label}
          placeholder="Palabras separadas por comas"
          value={Array.isArray(c.valor) ? c.valor : []}
          onChange={(valor) => onChange({ ...c, valor })}
        />
      )}
    </div>
  );
}

export function ConditionList({
  legend,
  name,
  value,
  facts,
  onChange,
}: {
  legend: string;
  /** Para nombrar cada campo, por ejemplo «Criterio 2, todas». */
  name: string;
  value: Condition[];
  facts: Fact[];
  onChange: (v: Condition[]) => void;
}) {
  return (
    <fieldset className="min-w-0 space-y-2">
      <legend className="mb-1 text-sm text-muted">{legend}</legend>
      {value.map((c, i) => (
        <div key={i} className="flex flex-wrap items-start gap-2 sm:flex-nowrap">
          <ConditionRow
            name={`${name} ${i + 1}`}
            value={c}
            facts={facts}
            onChange={(next) => onChange(value.map((x, j) => (j === i ? next : x)))}
          />
          <Order
            what={`condición de ${name}`}
            index={i}
            total={value.length}
            onRemove={() => onChange(value.filter((_, j) => j !== i))}
          />
        </div>
      ))}
      <Button
        aria-label={`Añadir condición a ${name}`}
        disabled={!facts.length}
        onClick={() => onChange([...value, newCondition(facts[0])])}
      >
        Añadir condición
      </Button>
    </fieldset>
  );
}

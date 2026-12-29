"use client";

import { useState } from "react";
import { Button, Panel } from "../ui";
import { HintsEditor } from "./hints";
import { INPUT, Labelled, ListInput } from "./inputs";
import {
  REJECTION,
  SECTION_KEYS,
  TYPE_LABEL,
  asked,
  emptyClaims,
  emptyLine,
  onPeople,
  renameFact,
  slug,
  unique,
  type Catalogue,
  type FieldType,
  type RuleLine,
  type SumName,
} from "./model";

const SUM: Record<SumName, string> = { suma_asegurada: "Suma asegurada", capital: "Capital asegurado" };

/** La ficha de un Ramo: cómo se llama, cómo se reconoce, qué limita sus decisiones y qué se consulta fuera. */
export function LineEditor({
  line,
  lookups,
  update,
  onRemove,
}: {
  line: RuleLine;
  lookups: Catalogue["new_line"]["lookups"];
  update: (change: (l: RuleLine) => void) => void;
  onRemove: () => void;
}) {
  // Se pregunta con el NIF o con un campo que siempre conste.
  const askable = (type: FieldType) => [
    ...(type === "texto" ? [{ id: "nif", etiqueta: "NIF del tomador" }] : []),
    ...line.campos.filter((f) => f.tipo === type && asked(f)),
  ];
  const texts = askable("texto").filter((f) => f.id !== "nif");
  const people = onPeople(line);

  const ask = (id: string, types: FieldType[], k: number, value: string) =>
    update((x) => {
      const now = [x.consultas.find((u) => u.consulta === id)?.con ?? []].flat();
      const con = types.map((_, j) => (j === k ? value : (now[j] ?? "")));
      const next = { consulta: id, con: types.length > 1 ? con : con[0] };
      x.consultas = lookups.flatMap((l) => (l.id !== id ? x.consultas.filter((u) => u.consulta === l.id) : con.some(Boolean) ? [next] : []));
      if (onPeople(x)) x.rechazo = "propuesta";
    });

  return (
    <Panel title="Ficha del ramo" aside={<Button onClick={onRemove}>Quitar el ramo</Button>}>
      <div className="grid items-start gap-3 p-4 sm:grid-cols-2">
        <Labelled label="Nombre del ramo" hint={`Código: ${line.id}`}>
          <input required minLength={3} maxLength={40} value={line.nombre} onChange={(e) => update((l) => void (l.nombre = e.target.value))} className={INPUT} />
        </Labelled>
        <Labelled label="Qué cubre" hint="Lo lee la IA para reconocer una solicitud.">
          <input required minLength={10} maxLength={200} value={line.descripcion} onChange={(e) => update((l) => void (l.descripcion = e.target.value))} className={INPUT} />
        </Labelled>
        <Labelled label="Títulos con los que se reconoce" hint="Separados por comas. Valen si la IA no responde.">
          <ListInput value={line.titulos} onChange={(v) => update((l) => void (l.titulos = v))} />
        </Labelled>
        <Labelled label="Palabras con las que se reconoce" hint="Separadas por comas. Hacen falta dos a la vez.">
          <ListInput value={line.palabras} onChange={(v) => update((l) => void (l.palabras = v))} />
        </Labelled>
        <Labelled label="Importe asegurado" hint="Limita quién decide y cuántas firmas hacen falta.">
          <select
            value={line.suma.campo}
            onChange={(e) =>
              update((l) => {
                const campo = e.target.value as SumName;
                renameFact(l, l.suma.campo, campo);
                l.suma = { ...l.suma, campo, etiqueta: SUM[campo] };
              })
            }
            className={INPUT}
          >
            {Object.entries(SUM).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </Labelled>
        <Labelled label="Etiqueta del importe asegurado" hint="Como viene en las solicitudes.">
          <input required minLength={3} maxLength={48} value={line.suma.etiqueta} onChange={(e) => update((l) => void (l.suma.etiqueta = e.target.value))} className={INPUT} />
        </Labelled>
        <Labelled label="Qué pasa con un rechazo" hint={people ? "En un seguro de personas lo firma siempre una persona." : undefined}>
          <select disabled={people} value={people ? "propuesta" : line.rechazo} onChange={(e) => update((l) => void (l.rechazo = e.target.value as RuleLine["rechazo"]))} className={INPUT}>
            {Object.entries(REJECTION).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </Labelled>
        <Labelled label="Reglas de sus siniestros">
          <select
            value={line.siniestros ? "propias" : "comunes"}
            onChange={(e) => update((l) => void (l.siniestros = e.target.value === "propias" ? emptyClaims() : null))}
            className={INPUT}
          >
            <option value="comunes">Las comunes de la compañía</option>
            <option value="propias">Propias de este ramo</option>
          </select>
        </Labelled>
        <HintsEditor name="importe asegurado" value={line.suma} onChange={(change) => update((l) => void Object.assign(l.suma, change))} />
      </div>
      <fieldset className="space-y-3 border-t border-line p-4">
        <legend className="float-left mb-2 w-full text-sm font-semibold">Qué se consulta fuera</legend>
        {lookups.map((l) => {
          const now = [line.consultas.find((u) => u.consulta === l.id)?.con ?? []].flat();
          return (
            <div key={l.id} className="clear-both grid gap-3 sm:auto-cols-fr sm:grid-flow-col">
              {l.types.map((type, k) => (
                <Labelled key={k} label={l.types.length > 1 ? `${l.label}: ${TYPE_LABEL[type].toLowerCase()}` : l.label} hint={k ? undefined : l.description}>
                  <select value={now[k] ?? ""} required={now.length > 0 && l.types.length > 1} onChange={(e) => ask(l.id, l.types, k, e.target.value)} className={INPUT}>
                    <option value="">No se consulta</option>
                    {askable(type).map((f) => (
                      <option key={f.id} value={f.id}>
                        Con {f.etiqueta}
                      </option>
                    ))}
                  </select>
                </Labelled>
              ))}
            </div>
          );
        })}
      </fieldset>
      <fieldset className="border-t border-line p-4">
        <legend className="float-left mb-2 w-full text-sm font-semibold">Investigación de la actividad</legend>
        <div className="clear-both grid items-start gap-3 sm:grid-cols-2">
          <Labelled label="Actividad que se investiga" hint="Si la tarifa no la reconoce, un agente la busca y lo que encuentra lo valora el código.">
            <select
              value={line.investigacion?.actividad ?? ""}
              onChange={(e) =>
                update((l) => {
                  const actividad = e.target.value;
                  l.investigacion = actividad ? { actividad, direccion: l.investigacion?.direccion ?? null } : null;
                })
              }
              className={INPUT}
            >
              <option value="">No se investiga</option>
              {texts.map((f) => (
                <option key={f.id} value={f.id}>
                  {f.etiqueta}
                </option>
              ))}
            </select>
          </Labelled>
          {line.investigacion && (
            <Labelled label="Dirección para consultar la última inspección">
              <select
                value={line.investigacion.direccion ?? ""}
                onChange={(e) => update((l) => void (l.investigacion!.direccion = e.target.value || null))}
                className={INPUT}
              >
                <option value="">No se consulta</option>
                {texts.map((f) => (
                  <option key={f.id} value={f.id}>
                    {f.etiqueta}
                  </option>
                ))}
              </select>
            </Labelled>
          )}
        </div>
      </fieldset>
    </Panel>
  );
}

/** El código sale del nombre y ya no cambia: es el que llevan los expedientes. */
export function AddLine({ taken, onAdd }: { taken: string[]; onAdd: (line: RuleLine) => void }) {
  const [name, setName] = useState<string | null>(null);
  if (name === null) return <Button onClick={() => setName("")}>Añadir un ramo</Button>;
  const base = slug(name, "_", 40).replace(/_|^\d+/g, "").slice(0, 18);
  const add = () => onAdd(emptyLine(name.trim(), unique(base, new Set([...taken, ...SECTION_KEYS]), "")));
  return (
    <div role="group" aria-label="Añadir un ramo" className="flex flex-wrap items-end gap-2">
      <Labelled label="Nombre del ramo nuevo">
        <input autoFocus maxLength={40} value={name} onChange={(e) => setName(e.target.value)} className={INPUT} />
      </Labelled>
      <Button variant="primary" disabled={base.length < 3} onClick={add}>
        Añadir
      </Button>
      <Button onClick={() => setName(null)}>Cancelar</Button>
    </div>
  );
}

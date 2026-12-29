"use client";

import { useState } from "react";
import { Button, Panel } from "../ui";
import { INPUT, Labelled, ListInput } from "./inputs";
import { SECTION_KEYS, emptyLine, slug, unique, type Catalogue, type RuleLine } from "./model";

/** La ficha de un Ramo configurable: cómo se llama, cómo se reconoce y qué se consulta fuera. */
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
  // Se pregunta con el NIF o con un texto que siempre conste.
  const known = [
    { id: "nif", etiqueta: "NIF del tomador" },
    ...line.campos.filter((f) => f.id && f.tipo === "texto" && f.si_falta === "pedir" && !f.solo_si.length),
  ];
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
      </div>
      <fieldset className="space-y-3 border-t border-line p-4">
        <legend className="float-left mb-2 w-full text-sm font-semibold">Qué se consulta fuera</legend>
        {lookups.map((l) => (
          <Labelled key={l.id} label={l.label} hint={l.description} className="clear-both">
            <select
              value={line.consultas.find((u) => u.consulta === l.id)?.con ?? ""}
              onChange={(e) =>
                update((x) => {
                  const con = e.target.value;
                  x.consultas = lookups.flatMap(({ id }) => {
                    const now = id === l.id ? con : x.consultas.find((u) => u.consulta === id)?.con;
                    return now ? [{ consulta: id, con: now }] : [];
                  });
                })
              }
              className={INPUT}
            >
              <option value="">No se consulta</option>
              {known.map((f) => (
                <option key={f.id} value={f.id}>
                  Con {f.etiqueta}
                </option>
              ))}
            </select>
          </Labelled>
        ))}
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

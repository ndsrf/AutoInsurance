"use client";

import { Button, Empty, Panel } from "../ui";
import { ConditionList } from "./conditions";
import { INPUT, Labelled, ListInput, Order } from "./inputs";
import {
  MISSING,
  TYPE_LABEL,
  factsOf,
  renameFact,
  slug,
  unique,
  type OwnField,
  type Section,
  type SectionInfo,
} from "./model";

// Datos del documento a los que puede mirar un «solo si»: los calculados y los de consultas no valen.
const NOT_SIMPLE = ["prima", "siniestros_previos", "con_antecedentes"];

export function FieldsEditor({
  section,
  info,
  update,
}: {
  section: Section;
  info: SectionInfo;
  update: (change: (s: Section) => void) => void;
}) {
  const fields = section.campos ?? [];
  const facts = factsOf(info, section);
  const set = (i: number, change: Partial<OwnField>) => update((s) => void Object.assign(s.campos![i], change));

  const relabel = (i: number, etiqueta: string) =>
    update((s) => {
      const f = s.campos![i];
      f.etiqueta = etiqueta;
      if (!f._new) return;
      const taken = new Set([...info.facts.filter((x) => !x.own).map((x) => x.name), ...s.campos!.filter((x) => x !== f).map((x) => x.id)]);
      const base = slug(etiqueta, "_", 36).replace(/^[\d_]+/, "");
      const id = base ? unique(base, taken, "_") : "";
      // Vacío un momento mientras se reescribe: se conserva el anterior para no perder las referencias.
      if (id) {
        renameFact(s, f.id, id);
        f.id = id;
      }
    });

  return (
    <Panel title="Campos propios">
      <p className="border-b border-line px-4 py-2 text-sm text-muted">
        Un campo solo se pide si alguna regla o la prima lo usa y se cumple su «solo si».
      </p>
      {fields.length === 0 && <Empty>Esta compañía no pide ningún dato propio en esta sección.</Empty>}
      <ol className="divide-y divide-line">
        {fields.map((f, i) => (
          <li key={i} aria-label={`Campo propio ${i + 1}`} className="space-y-3 p-4">
            <div className="flex flex-wrap items-end gap-2">
              <Labelled label={`Etiqueta del campo ${i + 1}`} className="flex-1 basis-48">
                <input required minLength={3} maxLength={48} value={f.etiqueta} onChange={(e) => relabel(i, e.target.value)} className={INPUT} />
              </Labelled>
              <Order what="campo" index={i} total={fields.length} onRemove={() => update((s) => void s.campos!.splice(i, 1))} />
            </div>
            <div className="grid items-start gap-3 sm:grid-cols-2 lg:grid-cols-3">
              <Labelled label={`Tipo del campo ${i + 1}`}>
                <select
                  value={f.tipo}
                  onChange={(e) => {
                    const tipo = e.target.value as OwnField["tipo"];
                    set(i, { tipo, valores: tipo === "opcion" ? f.valores : [] });
                  }}
                  className={INPUT}
                >
                  {Object.entries(TYPE_LABEL).map(([k, v]) => (
                    <option key={k} value={k}>
                      {v}
                    </option>
                  ))}
                </select>
              </Labelled>
              {f.tipo === "opcion" && (
                <Labelled label={`Opciones del campo ${i + 1}`} hint="Separadas por comas.">
                  <ListInput required value={f.valores} onChange={(valores) => set(i, { valores: valores.map((v) => v.toLowerCase()) })} />
                </Labelled>
              )}
              <Labelled label={`Si falta el campo ${i + 1}`}>
                <select value={f.si_falta} onChange={(e) => set(i, { si_falta: e.target.value as OwnField["si_falta"] })} className={INPUT}>
                  {Object.entries(MISSING).map(([k, v]) => (
                    <option key={k} value={k}>
                      {v}
                    </option>
                  ))}
                </select>
              </Labelled>
            </div>
            <Labelled label={`Pregunta para el bróker del campo ${i + 1}`}>
              <input maxLength={200} value={f.pregunta} onChange={(e) => set(i, { pregunta: e.target.value })} className={INPUT} />
            </Labelled>
            <ConditionList
              legend="Solo si (opcional)"
              name={`Campo ${i + 1}, solo si`}
              value={f.solo_si}
              facts={facts.filter((x) => (x.own ? x.name !== f.id && !fields.find((o) => o.id === x.name)?.solo_si.length : !x.may_miss && !NOT_SIMPLE.includes(x.name)))}
              onChange={(solo_si) => set(i, { solo_si })}
            />
            {f.id && <p className="text-xs text-muted">Código: {f.id}</p>}
          </li>
        ))}
      </ol>
      <div className="border-t border-line p-4">
        <Button
          onClick={() =>
            update((s) => void (s.campos ??= []).push({ id: "", etiqueta: "", tipo: "texto", valores: [], pregunta: "", solo_si: [], si_falta: "pedir", _new: true }))
          }
        >
          Añadir campo
        </Button>
      </div>
    </Panel>
  );
}

"use client";

import { Button, Empty, Panel } from "../ui";
import { ConditionList } from "./conditions";
import { HintsEditor } from "./hints";
import { INPUT, Labelled, ListInput, Order } from "./inputs";
import {
  MISSING,
  NO_HINTS,
  TYPE_LABEL,
  factsOf,
  renameFact,
  slug,
  unique,
  type FieldType,
  type Grouping,
  type OwnField,
  type RuleLine,
  type SectionInfo,
} from "./model";

export function FieldsEditor({
  line,
  info,
  update,
}: {
  line: RuleLine;
  info: SectionInfo;
  update: (change: (l: RuleLine) => void) => void;
}) {
  const fields = line.campos;
  const facts = factsOf(info, line);
  // Un «solo si» mira datos del documento que siempre se aplican: ni calculados ni de Consultas.
  const simple = [line.suma.campo as string, ...fields.filter((f) => !f.solo_si.length).map((f) => f.id)];
  const set = (i: number, change: Partial<OwnField>) => update((s) => void Object.assign(s.campos[i], change));

  const relabel = (i: number, etiqueta: string) =>
    update((s) => {
      const f = s.campos[i];
      f.etiqueta = etiqueta;
      if (!f._new) return;
      const taken = new Set([...info.facts.filter((x) => !x.own).map((x) => x.name), ...[...s.campos, ...s.calculados].filter((x) => x !== f).map((x) => x.id)]);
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
        Los datos de la solicitud, además de los de cualquier ramo. Solo se piden cuando se cumple su «solo si».
      </p>
      {fields.length === 0 && <Empty>Esta compañía no pide ningún dato propio en esta sección.</Empty>}
      <ol className="divide-y divide-line">
        {fields.map((f, i) => (
          <li key={i} aria-label={`Campo propio ${i + 1}`} className="space-y-3 p-4">
            <div className="flex flex-wrap items-end gap-2">
              <Labelled label={`Etiqueta del campo ${i + 1}`} className="flex-1 basis-48">
                <input required minLength={3} maxLength={48} value={f.etiqueta} onChange={(e) => relabel(i, e.target.value)} className={INPUT} />
              </Labelled>
              <Order what="campo" index={i} total={fields.length} onRemove={() => update((s) => void s.campos.splice(i, 1))} />
            </div>
            <div className="grid items-start gap-3 sm:grid-cols-2 lg:grid-cols-3">
              <Labelled label={`Tipo del campo ${i + 1}`}>
                <select
                  value={f.tipo}
                  onChange={(e) => {
                    const tipo = e.target.value as FieldType;
                    set(i, { tipo, valores: tipo === "opcion" ? f.valores : [], agrupa: tipo === "texto" ? f.agrupa : null });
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
            <HintsEditor name={`campo ${i + 1}`} value={f} onChange={(change) => set(i, change)} />
            {f.tipo === "texto" && <GroupingEditor name={`campo ${i + 1}`} value={f.agrupa} onChange={(agrupa) => set(i, { agrupa })} />}
            <ConditionList
              legend="Solo si (opcional)"
              name={`Campo ${i + 1}, solo si`}
              value={f.solo_si}
              facts={facts.filter((x) => x.name !== f.id && simple.includes(x.name))}
              onChange={(solo_si) => set(i, { solo_si })}
            />
            {f.id && <p className="text-xs text-muted">Código: {f.id}</p>}
          </li>
        ))}
      </ol>
      <div className="border-t border-line p-4">
        <Button
          onClick={() =>
            update((s) => void s.campos.push({ id: "", etiqueta: "", tipo: "texto", valores: [], pregunta: "", solo_si: [], si_falta: "pedir", agrupa: null, ...NO_HINTS, _new: true }))
          }
        >
          Añadir campo
        </Button>
      </div>
    </Panel>
  );
}

/** Lo que escribe el bróker, reducido a unas opciones. Gana el primer grupo que encaja. */
function GroupingEditor({ name, value, onChange }: { name: string; value: Grouping | null; onChange: (v: Grouping | null) => void }) {
  const lower = (v: string[]) => v.map((x) => x.toLowerCase());
  const set = (j: number, change: Partial<Grouping["grupos"][number]>) =>
    onChange({ ...value!, grupos: value!.grupos.map((g, x) => (x === j ? { ...g, ...change } : g)) });
  const empty = { es: "", si_dice: [], salvo: [] };
  return (
    <div className="space-y-2 text-sm">
      <label className="flex items-center gap-1.5">
        <input
          type="checkbox"
          aria-label={`Agrupar las respuestas del ${name}`}
          checked={!!value}
          onChange={(e) => onChange(e.target.checked ? { grupos: [empty], resto: "" } : null)}
          className="accent-brand"
        />
        Agrupar las respuestas: las reglas ven el grupo, no el texto
      </label>
      {value && (
        <fieldset className="space-y-2">
          <legend className="mb-1 text-muted">Grupos. Gana el primero que encaja.</legend>
          {value.grupos.map((g, j) => (
            <div key={j} className="flex flex-wrap items-end gap-2">
              <Labelled label={`Grupo ${j + 1} del ${name}`} className="flex-1 basis-28">
                <input required value={g.es} onChange={(e) => set(j, { es: e.target.value.toLowerCase() })} className={INPUT} />
              </Labelled>
              <Labelled label="Si dice alguna de" className="flex-1 basis-40">
                <ListInput required aria-label={`Grupo ${j + 1} del ${name}: si dice`} value={g.si_dice} onChange={(v) => set(j, { si_dice: lower(v) })} />
              </Labelled>
              <Labelled label="Salvo que diga" className="flex-1 basis-40">
                <ListInput aria-label={`Grupo ${j + 1} del ${name}: salvo`} value={g.salvo} onChange={(v) => set(j, { salvo: lower(v) })} />
              </Labelled>
              <Order what={`grupo del ${name}`} index={j} total={value.grupos.length} onRemove={() => onChange({ ...value, grupos: value.grupos.filter((_, x) => x !== j) })} />
            </div>
          ))}
          <Button aria-label={`Añadir grupo al ${name}`} onClick={() => onChange({ ...value, grupos: [...value.grupos, empty] })}>
            Añadir grupo
          </Button>
          <Labelled label={`Cualquier otra respuesta del ${name}`}>
            <input required value={value.resto} onChange={(e) => onChange({ ...value, resto: e.target.value.toLowerCase() })} className={INPUT} />
          </Labelled>
        </fieldset>
      )}
    </div>
  );
}

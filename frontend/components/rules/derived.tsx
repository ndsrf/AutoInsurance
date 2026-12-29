"use client";

import { Button, Empty, Panel } from "../ui";
import { INPUT, Labelled, ListInput, Order } from "./inputs";
import { renameFact, slug, unique, type Derived, type Fact, type RuleLine } from "./model";

/** Datos que salen de otros: la diferencia entre dos números o si un texto declara algo. */
export function DerivedEditor({ line, facts, update }: { line: RuleLine; facts: Fact[]; update: (change: (l: RuleLine) => void) => void }) {
  const computed = line.calculados.map((d) => d.id);
  const numbers = facts.filter((f) => f.type === "numero" && !computed.includes(f.name));
  const texts = line.campos.filter((f) => f.id && f.tipo === "texto" && !f.agrupa).map((f) => ({ name: f.id, label: f.etiqueta }));
  const set = (i: number, change: Partial<Derived>) => update((l) => void Object.assign(l.calculados[i], change));

  const relabel = (i: number, etiqueta: string) =>
    update((l) => {
      const d = l.calculados[i];
      d.etiqueta = etiqueta;
      const base = slug(etiqueta, "_", 36).replace(/^[\d_]+/, "");
      if (!d._new || !base) return;
      const taken = new Set([...facts.map((f) => f.name).filter((n) => n !== d.id), ...l.campos.map((f) => f.id)]);
      const id = unique(base, taken, "_");
      renameFact(l, d.id, id);
      d.id = id;
    });

  const pick = (label: string, value: string, from: { name: string; label: string }[], onChange: (v: string) => void) => (
    <Labelled label={label}>
      <select required value={value} onChange={(e) => onChange(e.target.value)} className={INPUT}>
        {!from.some((f) => f.name === value) && <option value={value}>{value ? `${value} (ya no existe)` : "Elige un dato"}</option>}
        {from.map((f) => (
          <option key={f.name} value={f.name}>
            {f.label}
          </option>
        ))}
      </select>
    </Labelled>
  );

  return (
    <Panel title="Datos calculados">
      {line.calculados.length === 0 && <Empty>Este ramo no calcula ningún dato.</Empty>}
      <ol className="divide-y divide-line">
        {line.calculados.map((d, i) => (
          <li key={i} aria-label={`Dato calculado ${i + 1}`} className="space-y-3 p-4">
            <div className="flex flex-wrap items-end gap-2">
              <Labelled label={`Etiqueta del dato calculado ${i + 1}`} className="flex-1 basis-48">
                <input required minLength={3} maxLength={48} value={d.etiqueta} onChange={(e) => relabel(i, e.target.value)} className={INPUT} />
              </Labelled>
              <Order what="dato calculado" index={i} total={line.calculados.length} onRemove={() => update((l) => void l.calculados.splice(i, 1))} />
            </div>
            <div className="grid items-start gap-3 sm:grid-cols-3">
              <Labelled label={`Cómo se calcula el dato ${i + 1}`}>
                <select
                  value={d.diferencia ? "diferencia" : "declara"}
                  onChange={(e) => set(i, e.target.value === "diferencia" ? { diferencia: ["", ""], declara: null, salvo: [] } : { diferencia: null, declara: "" })}
                  className={INPUT}
                >
                  <option value="diferencia">Diferencia entre dos números</option>
                  <option value="declara">Si un texto declara algo</option>
                </select>
              </Labelled>
              {d.diferencia ? (
                <>
                  {pick(`Primer número del dato ${i + 1}`, d.diferencia[0], numbers, (v) => set(i, { diferencia: [v, d.diferencia![1]] }))}
                  {pick(`Segundo número del dato ${i + 1}`, d.diferencia[1], numbers, (v) => set(i, { diferencia: [d.diferencia![0], v] }))}
                </>
              ) : (
                <>
                  {pick(`Texto del dato ${i + 1}`, d.declara ?? "", texts, (declara) => set(i, { declara }))}
                  <Labelled label={`Respuestas que no declaran nada, en el dato ${i + 1}`} hint="Separadas por comas.">
                    <ListInput value={d.salvo} onChange={(v) => set(i, { salvo: v.map((x) => x.toLowerCase()) })} />
                  </Labelled>
                </>
              )}
            </div>
            {d.id && <p className="text-xs text-muted">Código: {d.id}</p>}
          </li>
        ))}
      </ol>
      <div className="border-t border-line p-4">
        <Button onClick={() => update((l) => void l.calculados.push({ id: "", etiqueta: "", diferencia: ["", ""], declara: null, salvo: [], _new: true }))}>
          Añadir dato calculado
        </Button>
      </div>
    </Panel>
  );
}

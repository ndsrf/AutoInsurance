"use client";

import { Button, Panel } from "../ui";
import { INPUT, Labelled, ListInput, NumberInput, Order } from "./inputs";
import { termLabel, type SectionKey, type Terms } from "./model";

type Mapping = { tipo: string; cobertura: string }[];

export function TermsEditor({
  section,
  terms,
  update,
}: {
  section: SectionKey;
  terms: Terms;
  update: (change: (t: Terms) => void) => void;
}) {
  return (
    <Panel title="Condiciones">
      <div className="grid items-start gap-3 p-4 sm:grid-cols-2">
        {Object.entries(terms).map(([key, value]) => {
          const label = termLabel(section, key);
          if (key === "coberturas")
            return (
              <Labelled key={key} label={label} hint="Separadas por comas.">
                <ListInput required value={value as string[]} onChange={(v) => update((t) => void (t[key] = v))} />
              </Labelled>
            );
          if (key === "cobertura_por_tipo")
            return <MappingEditor key={key} label={label} rows={value as Mapping} onChange={(v) => update((t) => void (t[key] = v))} />;
          return (
            <Labelled key={key} label={label}>
              <NumberInput required value={value as number | null} onChange={(v) => update((t) => void (t[key] = v))} />
            </Labelled>
          );
        })}
      </div>
    </Panel>
  );
}

function MappingEditor({ label, rows, onChange }: { label: string; rows: Mapping; onChange: (v: Mapping) => void }) {
  const set = (i: number, change: Partial<Mapping[number]>) => onChange(rows.map((r, j) => (j === i ? { ...r, ...change } : r)));
  return (
    <fieldset className="space-y-2 sm:col-span-2">
      <legend className="mb-1 text-sm text-muted">{label} (gana el primer tipo que aparece en el parte)</legend>
      {rows.map((r, i) => (
        <div key={i} className="flex flex-wrap items-center gap-2">
          <input aria-label={`Tipo de siniestro ${i + 1}`} required value={r.tipo} onChange={(e) => set(i, { tipo: e.target.value })} className={`${INPUT} flex-1 basis-28`} />
          <input aria-label={`Cobertura del tipo ${i + 1}`} required value={r.cobertura} onChange={(e) => set(i, { cobertura: e.target.value })} className={`${INPUT} flex-1 basis-28`} />
          <Order what="tipo de siniestro" index={i} total={rows.length} onRemove={() => onChange(rows.filter((_, j) => j !== i))} />
        </div>
      ))}
      <Button onClick={() => onChange([...rows, { tipo: "", cobertura: "" }])}>Añadir tipo</Button>
    </fieldset>
  );
}

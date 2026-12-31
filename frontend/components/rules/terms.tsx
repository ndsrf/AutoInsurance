"use client";

import { Button, Panel } from "../ui";
import { INPUT, Labelled, ListInput, NumberInput, Order } from "./inputs";
import { FREQUENCIES, termLabel, type BrokerChanges, type ClaimPaper, type CoverPrice, type DeductibleOption, type Mapping, type Months, type Payments, type RuleLine, type SectionKey, type Sublimit, type Tax, type Terms } from "./model";

const PAPERS: ClaimPaper[] = ["factura", "informe"];

export function TermsEditor({
  section,
  line,
  terms,
  covers = [],
  update,
}: {
  section: SectionKey;
  line?: RuleLine;
  terms: Terms;
  /** Las coberturas de un Ramo, para elegir entre ellas. */
  covers?: string[];
  update: (change: (t: Terms) => void) => void;
}) {
  return (
    <Panel title="Condiciones">
      <div className="grid items-start gap-3 p-4 sm:grid-cols-2">
        {Object.entries(terms).map(([key, value]) => {
          const label = termLabel(section, key, line);
          if (key === "coberturas")
            return (
              <Labelled key={key} label={label} hint="Separadas por comas.">
                <ListInput required value={value as string[]} onChange={(v) => update((t) => void (t[key] = v))} />
              </Labelled>
            );
          if (key === "otras_franquicias")
            return <DeductibleEditor key={key} label={label} rows={value as DeductibleOption[]} onChange={(v) => update((t) => void (t[key] = v))} />;
          if (key === "duracion_meses")
            return <MonthsEditor key={key} label={label} months={value as Months} onChange={(v) => update((t) => void (t[key] = v))} />;
          if (key === "formas_de_pago")
            return <PaymentsEditor key={key} label={label} offered={value as Payments} onChange={(v) => update((t) => void (t[key] = v))} />;
          if (key === "cambios_del_broker")
            return <BrokerChangesEditor key={key} label={label} changes={value as BrokerChanges} covers={covers} onChange={(v) => update((t) => void (t[key] = v))} />;
          if (key === "impuestos")
            return <TaxEditor key={key} label={label} rows={value as Tax[]} onChange={(v) => update((t) => void (t[key] = v))} />;
          if (key === "sublimites")
            return <SublimitEditor key={key} label={label} rows={value as Sublimit[]} covers={covers} onChange={(v) => update((t) => void (t[key] = v))} />;
          if (key === "cobertura_por_tipo" || key === "tipos")
            return <MappingEditor key={key} label={label} rows={value as Mapping[]} covers={key === "tipos" ? covers : undefined} onChange={(v) => update((t) => void (t[key] = v))} />;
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

/** La cobertura que ya no existe sigue a la vista hasta que se elija otra. */
function CoverSelect({ label, value, covers, onChange }: { label: string; value: string; covers: string[]; onChange: (v: string) => void }) {
  return (
    <select aria-label={label} required value={value} onChange={(e) => onChange(e.target.value)} className={`${INPUT} flex-1 basis-28`}>
      {!covers.includes(value) && <option value={value}>{value ? `${value} (ya no existe)` : "Elige una cobertura"}</option>}
      {covers.map((c) => (
        <option key={c}>{c}</option>
      ))}
    </select>
  );
}

function DeductibleEditor({ label, rows, onChange }: { label: string; rows: DeductibleOption[]; onChange: (v: DeductibleOption[]) => void }) {
  const set = (i: number, change: Partial<DeductibleOption>) => onChange(rows.map((r, j) => (j === i ? { ...r, ...change } : r)));
  return (
    <fieldset className="space-y-2 sm:col-span-2">
      <legend className="mb-1 text-sm text-muted">
        {label}. De menor a mayor. 0,93 deja la prima en el 93 %, sin bajar de la mínima. Sin ninguna, otra franquicia la decide una persona.
      </legend>
      {rows.map((r, i) => (
        <div key={i} className="flex flex-wrap items-center gap-2 text-sm">
          <NumberInput required aria-label={`Franquicia ${i + 1} (EUR)`} value={r.importe} onChange={(importe) => set(i, { importe })} className="w-36!" />
          EUR, prima ×
          <NumberInput required aria-label={`Prima con la franquicia ${i + 1}`} value={r.vale} onChange={(vale) => set(i, { vale })} className="w-24!" />
          <Order what="franquicia" index={i} total={rows.length} onRemove={() => onChange(rows.filter((_, j) => j !== i))} />
        </div>
      ))}
      <Button onClick={() => onChange([...rows, { importe: null, vale: null }])}>Añadir franquicia</Button>
    </fieldset>
  );
}

function MonthsEditor({ label, months, onChange }: { label: string; months: Months; onChange: (v: Months) => void }) {
  return (
    <fieldset>
      <legend className="mb-1 text-sm text-muted">{label}</legend>
      <div className="flex flex-wrap items-center gap-2 text-sm">
        De
        <NumberInput required aria-label="Duración mínima en meses" value={months.minimo} onChange={(minimo) => onChange({ ...months, minimo })} className="w-20!" />
        a
        <NumberInput required aria-label="Duración máxima en meses" value={months.maximo} onChange={(maximo) => onChange({ ...months, maximo })} className="w-20!" />
      </div>
    </fieldset>
  );
}

function PaymentsEditor({ label, offered, onChange }: { label: string; offered: Payments; onChange: (v: Payments) => void }) {
  return (
    <fieldset className="space-y-2 sm:col-span-2">
      <legend className="mb-1 text-sm text-muted">{label}. 0,03 es un 3 %. El pago anual siempre se ofrece, sin recargo.</legend>
      {FREQUENCIES.map((name) => (
        <div key={name} className="flex flex-wrap items-center gap-2 text-sm">
          <label className="flex w-28 items-center gap-1.5">
            <input
              type="checkbox"
              checked={name in offered}
              onChange={(e) => onChange(Object.fromEntries(FREQUENCIES.filter((f) => (f === name ? e.target.checked : f in offered)).map((f) => [f, offered[f] ?? null])))}
              className="accent-brand"
            />
            {name}
          </label>
          {name in offered && (
            <NumberInput required aria-label={`Recargo del pago ${name}`} value={offered[name] ?? null} onChange={(v) => onChange({ ...offered, [name]: v })} className="w-24!" />
          )}
        </div>
      ))}
    </fieldset>
  );
}

function BrokerChangesEditor({ label, changes, covers, onChange }: { label: string; changes: BrokerChanges; covers: string[]; onChange: (v: BrokerChanges) => void }) {
  const set = (change: Partial<BrokerChanges>) => onChange({ ...changes, ...change });
  return (
    <fieldset className="space-y-3 sm:col-span-2">
      <legend className="mb-1 text-sm text-muted">
        {label}. Recibe otra oferta con su precio y tiene que aceptarla. Si pide algo que no está aquí, o el resultado no se aprueba solo, lo ve una persona.
      </legend>
      <div className="flex flex-wrap items-center gap-2 text-sm">
        Mover la fecha de efecto hasta
        <NumberInput required aria-label="Días que puede mover la fecha de efecto" value={changes.efecto_dias} onChange={(efecto_dias) => set({ efecto_dias })} className="w-20!" />
        días, antes o después. Con 0, no se mueve.
      </div>
      <label className="flex items-center gap-1.5 text-sm">
        <input type="checkbox" checked={changes.forma_de_pago} onChange={(e) => set({ forma_de_pago: e.target.checked })} className="accent-brand" />
        Cambiar a otra de las formas de pago que se ofrecen
      </label>
      <CoverPrices what="quitar" rows={changes.quitar_coberturas} covers={covers} onChange={(quitar_coberturas) => set({ quitar_coberturas })} />
      <CoverPrices what="añadir" rows={changes.anadir_coberturas} onChange={(anadir_coberturas) => set({ anadir_coberturas })} />
    </fieldset>
  );
}

/** Con `covers`, se elige entre las del ramo. Sin ellas, se escribe una que solo tiene quien la pide. */
function CoverPrices({ what, rows, covers, onChange }: { what: string; rows: CoverPrice[]; covers?: string[]; onChange: (v: CoverPrice[]) => void }) {
  const set = (i: number, change: Partial<CoverPrice>) => onChange(rows.map((r, j) => (j === i ? { ...r, ...change } : r)));
  return (
    <div className="space-y-2">
      <p className="text-sm">
        Coberturas que puede {what}. {covers ? "0,97 deja la prima en el 97 %." : "1,05 la sube un 5 %. Cada una necesita su tipo de siniestro."}
      </p>
      {rows.map((r, i) => (
        <div key={i} className="flex flex-wrap items-center gap-2 text-sm">
          {covers ? (
            <CoverSelect label={`Cobertura que puede ${what} ${i + 1}`} value={r.cobertura} covers={covers} onChange={(cobertura) => set(i, { cobertura })} />
          ) : (
            <input aria-label={`Cobertura que puede ${what} ${i + 1}`} required minLength={3} maxLength={60} value={r.cobertura} onChange={(e) => set(i, { cobertura: e.target.value })} className={`${INPUT} flex-1 basis-28`} />
          )}
          prima ×
          <NumberInput required aria-label={`Prima al ${what} la cobertura ${i + 1}`} value={r.vale} onChange={(vale) => set(i, { vale })} className="w-24!" />
          <Order what={`cobertura que puede ${what}`} index={i} total={rows.length} onRemove={() => onChange(rows.filter((_, j) => j !== i))} />
        </div>
      ))}
      <Button onClick={() => onChange([...rows, { cobertura: "", vale: null }])}>Añadir una que puede {what}</Button>
    </div>
  );
}

function TaxEditor({ label, rows, onChange }: { label: string; rows: Tax[]; onChange: (v: Tax[]) => void }) {
  const set = (i: number, change: Partial<Tax>) => onChange(rows.map((r, j) => (j === i ? { ...r, ...change } : r)));
  return (
    <fieldset className="space-y-2 sm:col-span-2">
      <legend className="mb-1 text-sm text-muted">{label}. 0,08 es un 8 %. Los de la suma asegurada se cobran por cada año.</legend>
      {rows.map((r, i) => (
        <div key={i} className="flex flex-wrap items-center gap-2 text-sm">
          <input aria-label={`Impuesto ${i + 1}`} required minLength={3} maxLength={60} value={r.nombre} onChange={(e) => set(i, { nombre: e.target.value })} className={`${INPUT} flex-1 basis-40`} />
          <NumberInput required aria-label={`Proporción del impuesto ${i + 1}`} value={r.vale} onChange={(vale) => set(i, { vale })} className="w-28!" />
          <select aria-label={`Base del impuesto ${i + 1}`} value={r.sobre} onChange={(e) => set(i, { sobre: e.target.value as Tax["sobre"] })} className={`${INPUT} w-auto!`}>
            <option value="prima">de la prima</option>
            <option value="suma">de la suma asegurada</option>
          </select>
          <Order what="impuesto" index={i} total={rows.length} onRemove={() => onChange(rows.filter((_, j) => j !== i))} />
        </div>
      ))}
      <Button onClick={() => onChange([...rows, { nombre: "", sobre: "prima", vale: null }])}>Añadir impuesto o recargo</Button>
    </fieldset>
  );
}

function SublimitEditor({ label, rows, covers, onChange }: { label: string; rows: Sublimit[]; covers: string[]; onChange: (v: Sublimit[]) => void }) {
  const set = (i: number, change: Partial<Sublimit>) => onChange(rows.map((r, j) => (j === i ? { ...r, ...change } : r)));
  return (
    <fieldset className="space-y-2 sm:col-span-2">
      <legend className="mb-1 text-sm text-muted">{label}. Las demás llegan a la suma asegurada.</legend>
      {rows.map((r, i) => (
        <div key={i} className="flex flex-wrap items-center gap-2">
          <CoverSelect label={`Cobertura con límite ${i + 1}`} value={r.cobertura} covers={covers} onChange={(cobertura) => set(i, { cobertura })} />
          <NumberInput required aria-label={`Límite de la cobertura ${i + 1}`} value={r.hasta} onChange={(hasta) => set(i, { hasta })} className="w-36!" />
          <Order what="límite de cobertura" index={i} total={rows.length} onRemove={() => onChange(rows.filter((_, j) => j !== i))} />
        </div>
      ))}
      <Button onClick={() => onChange([...rows, { cobertura: "", hasta: null }])}>Añadir límite</Button>
    </fieldset>
  );
}

/** Con `covers`, el de las reglas de siniestros de un Ramo: la cobertura se elige y se dice qué documentos hacen falta. */
function MappingEditor({
  label,
  rows,
  covers,
  onChange,
}: {
  label: string;
  rows: Mapping[];
  covers?: string[];
  onChange: (v: Mapping[]) => void;
}) {
  const set = (i: number, change: Partial<Mapping>) => onChange(rows.map((r, j) => (j === i ? { ...r, ...change } : r)));
  return (
    <fieldset className="space-y-2 sm:col-span-2">
      <legend className="mb-1 text-sm text-muted">
        {label} (gana el primer tipo que aparece en el parte){covers && ". Sin los documentos marcados, lo ve una persona."}
      </legend>
      {rows.map((r, i) => (
        <div key={i} className="flex flex-wrap items-center gap-2 text-sm">
          <input aria-label={`Tipo de siniestro ${i + 1}`} required value={r.tipo} onChange={(e) => set(i, { tipo: e.target.value })} className={`${INPUT} flex-1 basis-28`} />
          {covers ? (
            <>
              <CoverSelect label={`Cobertura del tipo ${i + 1}`} value={r.cobertura} covers={covers} onChange={(cobertura) => set(i, { cobertura })} />
              {PAPERS.map((p) => (
                <label key={p} className="flex items-center gap-1.5">
                  <input
                    type="checkbox"
                    aria-label={`Exigir ${p} en el tipo ${i + 1}`}
                    checked={!!r.documentos?.includes(p)}
                    onChange={(e) => set(i, { documentos: PAPERS.filter((x) => (x === p ? e.target.checked : r.documentos?.includes(x))) })}
                    className="accent-brand"
                  />
                  {p}
                </label>
              ))}
            </>
          ) : (
            <input aria-label={`Cobertura del tipo ${i + 1}`} required value={r.cobertura} onChange={(e) => set(i, { cobertura: e.target.value })} className={`${INPUT} flex-1 basis-28`} />
          )}
          <Order what="tipo de siniestro" index={i} total={rows.length} onRemove={() => onChange(rows.filter((_, j) => j !== i))} />
        </div>
      ))}
      <Button onClick={() => onChange([...rows, covers ? { tipo: "", cobertura: "", documentos: [] } : { tipo: "", cobertura: "" }])}>
        Añadir tipo
      </Button>
    </fieldset>
  );
}

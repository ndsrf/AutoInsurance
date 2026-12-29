"use client";

import { Badge, Button, Panel } from "../ui";
import { INPUT, Labelled, NumberInput, Order } from "./inputs";
import {
  DECISION,
  isNumeric,
  premiumText,
  type Example,
  type Fact,
  type Outcome,
  type Scalar,
  type Section,
  type SectionInfo,
  type Trial,
} from "./model";

export const matches = (expected: Example["esperado"], got: Trial) =>
  got.got === expected.decision &&
  (expected.prima == null || (got.premium != null && Math.abs(got.premium - expected.prima) < 0.005));

export function CasesEditor({
  section,
  info,
  facts,
  results,
  stale,
  busy,
  onTry,
  update,
}: {
  section: Section;
  info: SectionInfo;
  facts: Fact[];
  /** En el orden de los casos, de la última prueba. */
  results: Trial[] | null;
  stale: boolean;
  busy: boolean;
  onTry: () => void;
  update: (change: (s: Section) => void) => void;
}) {
  const cases = section.pruebas.casos;
  const outcomes: Outcome[] = ["aprobar", ...info.actions];
  const inputs = facts.filter((f) => f.name !== "prima" && f.name !== "diferencia");
  const documents = Object.entries(section.pruebas.documentos);
  const set = (i: number, change: Partial<Example>) => update((s) => void Object.assign(s.pruebas.casos[i], change));
  const setDocuments = (rows: [string, Outcome][]) => update((s) => void (s.pruebas.documentos = Object.fromEntries(rows)));

  return (
    <Panel
      title="Casos de prueba"
      aside={
        <Button disabled={busy} onClick={onTry}>
          Probar
        </Button>
      }
    >
      {stale && results && (
        <p className="border-b border-line bg-warn-soft px-4 py-2 text-sm text-warn">
          Has cambiado algo desde la última prueba. Vuelve a probar.
        </p>
      )}
      <ol className="divide-y divide-line">
        {cases.map((c, i) => {
          const got = results?.[i];
          const ok = got && matches(c.esperado, got);
          const premiumDiffers =
            got && got.premium != null && c.esperado.prima != null && Math.abs(got.premium - c.esperado.prima) >= 0.005;
          return (
            <li key={i} aria-label={`Caso ${i + 1}`} className="space-y-3 p-4">
              <div className="flex flex-wrap items-end gap-2">
                <Labelled label={`Título del caso ${i + 1}`} className="flex-1 basis-48">
                  <input required maxLength={120} value={c.titulo} onChange={(e) => set(i, { titulo: e.target.value })} className={INPUT} />
                </Labelled>
                <Order what="caso" index={i} total={cases.length} onRemove={() => update((s) => void s.pruebas.casos.splice(i, 1))} />
              </div>
              <div className="grid gap-3 sm:grid-cols-2">
                <Labelled label={`Decisión esperada del caso ${i + 1}`}>
                  <select
                    value={c.esperado.decision}
                    onChange={(e) => set(i, { esperado: { ...c.esperado, decision: e.target.value as Outcome } })}
                    className={INPUT}
                  >
                    {outcomes.map((o) => (
                      <option key={o} value={o}>
                        {DECISION[o]}
                      </option>
                    ))}
                  </select>
                </Labelled>
                {info.base && (
                  <Labelled label={`Prima esperada del caso ${i + 1}`} hint="En EUR. Vacía si no se comprueba.">
                    <NumberInput value={c.esperado.prima} onChange={(prima) => set(i, { esperado: { ...c.esperado, prima } })} />
                  </Labelled>
                )}
              </div>
              {got && (
                <div role="status" aria-label={`Resultado del caso ${i + 1}`} className={`rounded-md px-3 py-2 text-sm ${ok ? "bg-ok-soft text-ok" : "bg-bad-soft text-bad"}`}>
                  <p>
                    <span className="font-semibold">{ok ? "Coincide." : "No coincide."}</span> Se obtiene {DECISION[got.got]}
                    {info.base && ` con ${premiumText(got.premium).toLowerCase()} de prima`}.
                  </p>
                  {got.reasons.length > 0 && <p className="text-xs">{got.reasons.join(". ")}</p>}
                  {premiumDiffers && (
                    <Button
                      className="mt-1.5 text-ink"
                      aria-label={`Usar la prima obtenida en el caso ${i + 1}`}
                      onClick={() => set(i, { esperado: { ...c.esperado, prima: got.premium } })}
                    >
                      Usar la prima obtenida
                    </Button>
                  )}
                </div>
              )}
              <details>
                <summary className="cursor-pointer text-sm font-medium text-brand">
                  Datos del caso {i + 1} ({Object.keys(c.datos).length})
                </summary>
                <div className="mt-2 grid items-start gap-3 sm:grid-cols-2 lg:grid-cols-3">
                  {inputs.map((f) => (
                    <DataInput
                      key={f.name}
                      label={`${f.label} (caso ${i + 1})`}
                      fact={f}
                      value={c.datos[f.name]}
                      onChange={(v) =>
                        update((s) => {
                          const d = s.pruebas.casos[i].datos;
                          if (v === null) delete d[f.name];
                          else d[f.name] = v;
                        })
                      }
                    />
                  ))}
                </div>
              </details>
            </li>
          );
        })}
      </ol>
      <div className="border-t border-line p-4">
        <Button
          onClick={() =>
            update((s) => void s.pruebas.casos.push({ id: "", titulo: "", datos: {}, esperado: { decision: "aprobar", prima: null } }))
          }
        >
          Añadir caso
        </Button>
      </div>
      <fieldset className="space-y-2 border-t border-line p-4">
        <legend className="float-left mb-2 w-full text-sm font-semibold">
          Documentos del Golden Dataset en los que esta compañía decide otra cosa
        </legend>
        {documents.map(([id, decision], i) => (
          <div key={i} className="clear-both flex flex-wrap items-center gap-2">
            <input
              aria-label={`Documento ${i + 1}: identificador`}
              required
              value={id}
              onChange={(e) => setDocuments(documents.map((d, j) => (j === i ? [e.target.value, decision] : d)))}
              className={`${INPUT} w-32!`}
            />
            <select
              aria-label={`Documento ${i + 1}: decisión`}
              value={decision}
              onChange={(e) => setDocuments(documents.map((d, j) => (j === i ? [id, e.target.value as Outcome] : d)))}
              className={`${INPUT} w-48!`}
            >
              {outcomes.map((o) => (
                <option key={o} value={o}>
                  {DECISION[o]}
                </option>
              ))}
            </select>
            <Order what="documento" index={i} total={documents.length} onRemove={() => setDocuments(documents.filter((_, j) => j !== i))} />
          </div>
        ))}
        <Button className="clear-both" disabled={documents.some(([id]) => !id)} onClick={() => setDocuments([...documents, ["", "revisar"]])}>
          Añadir documento
        </Button>
      </fieldset>
      {results && !stale && results.every((r, i) => matches(cases[i].esperado, r)) && cases.length > 0 && (
        <p className="border-t border-line px-4 py-2">
          <Badge tone="ok">Coinciden todos los casos de {info.label}</Badge>
        </p>
      )}
    </Panel>
  );
}

function DataInput({
  label,
  fact,
  value,
  onChange,
}: {
  label: string;
  fact: Fact;
  value: Scalar | undefined;
  onChange: (v: Scalar | null) => void;
}) {
  const options = fact.type === "si_no" ? ["sí", "no"] : fact.type === "opcion" ? fact.options : null;
  return (
    <Labelled label={label}>
      {options ? (
        <select
          value={typeof value === "boolean" ? (value ? "sí" : "no") : String(value ?? "")}
          onChange={(e) => {
            const v = e.target.value;
            onChange(v === "" ? null : fact.type === "si_no" ? v === "sí" : v);
          }}
          className={INPUT}
        >
          <option value="">No consta</option>
          {options.map((o) => (
            <option key={o}>{o}</option>
          ))}
        </select>
      ) : isNumeric(fact.type) ? (
        <NumberInput value={typeof value === "number" ? value : null} onChange={onChange} />
      ) : (
        <input value={String(value ?? "")} onChange={(e) => onChange(e.target.value || null)} className={INPUT} />
      )}
    </Labelled>
  );
}

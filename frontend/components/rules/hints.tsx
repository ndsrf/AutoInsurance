"use client";

import { INPUT, Labelled, ListInput } from "./inputs";
import { HINT_LABEL, hintsText, type Hints } from "./model";

/** Cerrado mientras no haya ninguna: la mayoría de los campos se leen bien solo con su etiqueta. */
export function HintsEditor({ name, value, onChange }: { name: string; value: Hints; onChange: (change: Partial<Hints>) => void }) {
  const told = hintsText(value).length;
  return (
    <details className="col-span-full min-w-0 rounded-md border border-line px-3 py-2 text-sm">
      <summary className="cursor-pointer font-medium">
        Cómo lee la IA el {name}
        {told > 0 && <span className="text-muted"> ({told} {told === 1 ? "indicación" : "indicaciones"})</span>}
      </summary>
      <div className="mt-3 grid items-start gap-3 sm:grid-cols-2">
        <Labelled label={`${HINT_LABEL.como_leerlo} (${name})`} hint="Qué cuenta como este dato y qué no." className="sm:col-span-2">
          <input maxLength={300} value={value.como_leerlo} onChange={(e) => onChange({ como_leerlo: e.target.value })} className={INPUT} />
        </Labelled>
        <Labelled label={`${HINT_LABEL.tambien_aparece_como} (${name})`} hint="Otros nombres, separados por comas.">
          <ListInput value={value.tambien_aparece_como} onChange={(tambien_aparece_como) => onChange({ tambien_aparece_como })} />
        </Labelled>
        <Labelled label={`${HINT_LABEL.no_confundir_con} (${name})`} hint="Datos parecidos, separados por comas.">
          <ListInput value={value.no_confundir_con} onChange={(no_confundir_con) => onChange({ no_confundir_con })} />
        </Labelled>
        <Labelled label={`${HINT_LABEL.ejemplo} (${name})`} hint="Inventado: se envía al modelo tal cual, sin ocultar nada." className="sm:col-span-2">
          <input maxLength={200} value={value.ejemplo} onChange={(e) => onChange({ ejemplo: e.target.value })} className={INPUT} />
        </Labelled>
      </div>
    </details>
  );
}

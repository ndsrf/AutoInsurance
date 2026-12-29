"use client";

import { useState } from "react";
import { eur, num } from "@/lib/format";
import { ApiError, useSession } from "@/lib/session";
import { Badge, Button, Empty, Panel } from "../ui";
import { INPUT, Labelled, Problems } from "./inputs";
import {
  MISSING,
  THEN,
  TYPE_LABEL,
  decimal,
  termLabel,
  type Catalogue,
  type Fact,
  type FullVersion,
  type OwnField,
  type SectionKey,
  type Then,
} from "./model";

interface Proposal {
  section: SectionKey;
  part: "criterio" | "condicion" | "prima" | "paso" | "valor" | "campo";
  content: Record<string, unknown>;
  page: number;
  quote: string;
  doubts: string[];
  invalid: string | null;
}
interface Reading {
  proposals: Proposal[];
  discarded: number;
  warnings: string[];
  file: string;
  pages: number;
  base: string;
  simulated: boolean;
}

const PART = {
  criterio: "Criterio",
  condicion: "Condición",
  prima: "Prima",
  paso: "Paso de la prima",
  valor: "Valor de la tarifa",
  campo: "Campo propio",
};
const WORDS: Record<string, string> = {
  "<": "es menor que",
  "<=": "es como mucho",
  ">": "es mayor que",
  ">=": "es al menos",
  "=": "es",
  "!=": "no es",
  contiene: "contiene",
  en: "es una de",
};

/** Las condiciones llegan como en el fichero: `actividad contiene [casino, discoteca]`. */
function phrase(raw: unknown, facts: Fact[]): string {
  const m = /^\s*(\w+)\s*(<=|>=|!=|=|<|>|contiene|en)\s*(.+?)\s*$/.exec(String(raw));
  if (!m) return String(raw);
  const [, name, op, value] = m;
  const fact = facts.find((f) => f.name === name);
  const shown = value.replace(/^\[|\]$/g, "");
  return `${fact?.label ?? name} ${WORDS[op]} ${fact?.type === "dinero" && !Number.isNaN(Number(shown)) ? eur(Number(shown)) : shown}`;
}

function plain(p: Proposal, facts: Fact[]): string {
  const c = p.content;
  const list = (key: string) => ((c[key] as unknown[] | undefined) ?? []).map((x) => phrase(x, facts));
  if (p.part === "criterio") {
    const all = list("si").join(" y ");
    const any = list("si_alguna").join(" o ");
    return `Si ${[all, any].filter(Boolean).join(", y además ")}: ${THEN[c.entonces as Then] ?? c.entonces}. Motivo: ${c.motivo}`;
  }
  if (p.part === "valor") return `En el paso ${c.paso}, «${c.es}» pasa a valer ${decimal(Number(c.vale))}.`;
  if (p.part === "campo") {
    const f = c as unknown as OwnField;
    return `Pedir «${f.etiqueta}» (${TYPE_LABEL[f.tipo] ?? f.tipo}). Si falta: ${(MISSING[f.si_falta ?? "pedir"] ?? f.si_falta).toLowerCase()}.`;
  }
  if (p.part === "paso") return `Paso de la prima «${c.nombre}»: ${describe(c)}.`;
  return Object.entries(c)
    .map(([k, v]) => {
      const name = k === "prima_minima" ? "Prima mínima (EUR)" : k === "recargo_por_cobertura" ? "Recargo por cobertura" : termLabel(p.section, k);
      return `${name}: ${typeof v === "number" ? decimal(v) : JSON.stringify(v)}`;
    })
    .join(". ");
}

const describe = (c: Record<string, unknown>) =>
  Object.entries(c)
    .filter(([k, v]) => k !== "nombre" && v != null)
    .map(([k, v]) => `${k.replaceAll("_", " ")} ${typeof v === "object" ? JSON.stringify(v) : v}`)
    .join(", ");

export function ManualTab({
  catalogue,
  onDraft,
}: {
  catalogue: Catalogue;
  onDraft: (version: string) => Promise<void>;
}) {
  const { call, notify } = useSession();
  const [file, setFile] = useState<File | null>(null);
  const [reading, setReading] = useState<Reading | null>(null);
  const [chosen, setChosen] = useState<Set<number>>(new Set());
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [problems, setProblems] = useState<string[]>([]);

  const guard = async (action: () => Promise<void>) => {
    setBusy(true);
    setProblems([]);
    try {
      await action();
    } catch (e) {
      if (e instanceof ApiError && e.status === 422) setProblems(e.details);
      else notify((e as Error).message, "bad");
    } finally {
      setBusy(false);
    }
  };

  const read = () =>
    guard(async () => {
      const body = new FormData();
      body.append("file", file!);
      setReading(null);
      const r = await call<Reading>("/rules/proposals", "POST", body);
      setReading(r);
      setChosen(new Set(r.proposals.flatMap((p, i) => (p.doubts.length || p.invalid ? [] : [i]))));
    });

  const draft = () =>
    guard(async () => {
      const r = reading!;
      const saved = await call<FullVersion>("/rules/proposals/draft", "POST", {
        file: r.file,
        base: r.base,
        proposals: r.proposals.filter((_, i) => chosen.has(i)),
        notes,
      });
      notify(`Borrador ${saved.version} creado. Pruébalo y que lo apruebe otra persona`);
      await onDraft(saved.version);
    });

  return (
    <div className="space-y-4">
      <Panel title="Proponer reglas a partir de un manual">
        <div className="space-y-3 p-4 text-sm">
          <p>
            La IA solo propone. Tú eliges, pruebas el borrador y otra persona lo aprueba. Ninguna propuesta cambia nada por sí
            sola.
          </p>
          <Labelled label="Manual (PDF, TXT o MD)">
            <input
              type="file"
              accept=".pdf,.txt,.md"
              onChange={(e) => {
                setFile(e.target.files?.[0] ?? null);
                setReading(null);
                setProblems([]);
              }}
              className={INPUT}
            />
          </Labelled>
          <Button variant="primary" disabled={busy || !file} onClick={read}>
            {busy && !reading ? "Leyendo…" : "Leer el manual"}
          </Button>
          {!reading && <Problems list={problems} />}
        </div>
      </Panel>
      {reading && (
        <Panel
          title={`Propuestas de ${reading.file}`}
          aside={<span className="text-xs text-muted">{num(reading.pages)} {reading.pages === 1 ? "página" : "páginas"}, sobre {reading.base}</span>}
        >
          <div className="space-y-2 px-4 py-3 text-sm">
            {reading.simulated && (
              <p className="rounded-md bg-warn-soft px-3 py-1.5 text-warn">
                Lector simulado: no se ha llamado a ningún proveedor de IA y solo reconoce unas pocas frases.
              </p>
            )}
            {reading.warnings.map((w) => (
              <p key={w} className="rounded-md bg-warn-soft px-3 py-1.5 text-warn">
                {w}
              </p>
            ))}
            {reading.discarded > 0 && (
              <p className="text-muted">Descartadas por no tener una cita literal en el manual: {num(reading.discarded)}.</p>
            )}
          </div>
          {reading.proposals.length === 0 && <Empty>No hay ninguna propuesta con cita en este manual.</Empty>}
          {catalogue.sections.map((s) => {
            const mine = reading.proposals.map((p, i) => [p, i] as const).filter(([p]) => p.section === s.key);
            if (!mine.length) return null;
            return (
              <section key={s.key} aria-label={`Propuestas de ${s.label}`} className="border-t border-line">
                <h3 className="px-4 pt-3 text-sm font-semibold">{s.label}</h3>
                <ul className="divide-y divide-line">
                  {mine.map(([p, i]) => (
                    <li key={i} className="px-4 py-3 text-sm">
                      <label className="flex items-start gap-3">
                        <input
                          type="checkbox"
                          aria-label={`Usar propuesta ${i + 1}: ${plain(p, s.facts)}`}
                          className="mt-1 accent-brand"
                          disabled={!!p.invalid}
                          checked={chosen.has(i)}
                          onChange={(e) => {
                            const next = new Set(chosen);
                            if (e.target.checked) next.add(i);
                            else next.delete(i);
                            setChosen(next);
                          }}
                        />
                        <span className="min-w-0 space-y-1 break-words">
                          <span className="block">
                            <Badge>{PART[p.part]}</Badge> <span className="font-medium">{plain(p, s.facts)}</span>
                          </span>
                          <span className="block text-muted">
                            Página {p.page}: «{p.quote}»
                          </span>
                          {p.doubts.map((d) => (
                            <span key={d} className="block text-warn">
                              Revisa: {d}
                            </span>
                          ))}
                          {p.invalid && <span className="block text-bad">No se puede usar: {p.invalid}</span>}
                        </span>
                      </label>
                    </li>
                  ))}
                </ul>
              </section>
            );
          })}
          {reading.proposals.length > 0 && (
            <div className="space-y-3 border-t border-line p-4 text-sm">
              <Problems list={problems} />
              <Labelled label="Notas del borrador (opcional)">
                <input maxLength={500} value={notes} onChange={(e) => setNotes(e.target.value)} className={INPUT} />
              </Labelled>
              <Button variant="primary" disabled={busy || chosen.size === 0} onClick={draft}>
                Crear borrador con lo elegido
              </Button>
            </div>
          )}
        </Panel>
      )}
    </div>
  );
}

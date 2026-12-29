"use client";

import { useState } from "react";
import { ApiError, useSession } from "@/lib/session";
import type { Evidence, FieldSpec } from "@/lib/types";
import { display } from "../case";
import { HINT_LABEL, clean, type Content, type Hints, type SectionKey } from "./model";
import { Badge, Button, Cell, Panel, Table } from "../ui";
import { INPUT, Labelled, Problems } from "./inputs";

interface Result {
  file: string;
  with_ai: boolean;
  simulated: boolean;
  compared: boolean;
  fields: (Evidence & FieldSpec & { before: Evidence | null; untested: (keyof Hints)[] })[];
}

/** Un documento, leído con lo que se está escribiendo. No se guarda ni abre ningún expediente. */
export function ReadingTrial({ content, section }: { content: Content; section: SectionKey }) {
  const { call, notify } = useSession();
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [problems, setProblems] = useState<string[]>([]);
  const [result, setResult] = useState<{ read: Result; of: string } | null>(null);
  const now = JSON.stringify(content);
  const read = result?.read;
  const ignored = read?.fields.filter((f) => f.untested.length) ?? [];

  const attempt = async () => {
    setBusy(true);
    setProblems([]);
    setResult(null);
    const body = new FormData();
    body.append("file", file!);
    body.append("section", section);
    body.append("content", JSON.stringify(clean(content)));
    try {
      setResult({ read: await call<Result>("/rules/read", "POST", body), of: now });
    } catch (e) {
      if (e instanceof ApiError && e.status === 422) setProblems(e.details);
      else notify((e as Error).message, "bad");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Panel title="Probar lectura">
      <div className="space-y-3 p-4 text-sm">
        <p className="text-muted">Qué saca la IA de cada campo, y de qué frase, con lo que has escrito. No se guarda nada.</p>
        <div className="flex flex-wrap items-end gap-2">
          <Labelled label="Solicitud para probar (PDF)" className="flex-1 basis-60">
            <input type="file" accept="application/pdf,.pdf" onChange={(e) => setFile(e.target.files?.[0] ?? null)} className={INPUT} />
          </Labelled>
          <Button disabled={!file || busy} onClick={attempt}>
            {busy ? "Leyendo…" : "Probar lectura"}
          </Button>
        </div>
        <Problems list={problems} />
        {result && result.of !== now && <p className="text-warn">Has cambiado algo después de esta prueba.</p>}
        {read && !read.with_ai && (
          <p className="text-warn">Es un formato conocido: lo lee el código, y las indicaciones no se usan.</p>
        )}
        {ignored.length > 0 && (
          <p className="text-warn">
            El lector simulado no tiene en cuenta: {ignored.map((f) => `${f.untested.map((k) => HINT_LABEL[k].toLowerCase()).join(", ")} en ${f.label}`).join("; ")}.
            Para probarlo hace falta un modelo real.
          </p>
        )}
      </div>
      {read && (
        <Table head={["Campo", ...(read.compared ? ["Con las reglas en vigor"] : []), "Con lo que has escrito", "De dónde sale"]}>
          {read.fields.map((f) => {
            const [now, before] = [display(f, f), f.before && display(f, f.before)];
            const changed = before !== null && before !== now;
            return (
              <tr key={f.name}>
                <Cell className="min-w-32">{f.label}</Cell>
                {read.compared && <Cell className="text-muted">{before}</Cell>}
                <Cell className={changed ? "font-semibold" : ""}>
                  {now} {changed && <Badge tone="info">Cambia</Badge>}
                </Cell>
                <Cell className="min-w-48 break-words">
                  {f.quote ? `«${f.quote}», página ${f.page}` : ""}
                  {f.note && <span className="block text-warn">{f.note}</span>}
                </Cell>
              </tr>
            );
          })}
        </Table>
      )}
    </Panel>
  );
}

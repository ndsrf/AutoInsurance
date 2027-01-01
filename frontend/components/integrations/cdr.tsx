"use client";

import { useState } from "react";
import { isReadOnly, useAction, useApi, useSession } from "@/lib/session";
import type { Policy } from "@/lib/types";
import { Button, Empty, ErrorNote, Panel, Tabs } from "../ui";
import { Code } from "./code";
import { ENTITIES, type Records } from "./model";

const FIELD = "rounded-md border border-line bg-surface px-2 py-1.5 text-ink";

export function CdrTab({ about, onPick, sees }: { about: string; onPick: (ref: string) => void; sees: boolean }) {
  const { user } = useSession();
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <p className="max-w-3xl text-sm text-muted">
          El mismo dato, en el formato canónico de la plataforma. Sigue los nombres del Core Data Record de ACORD, con los códigos que pide
          España. No es un formato certificado por ACORD.
        </p>
        <p className="flex gap-4 text-sm font-semibold text-brand">
          <a className="hover:underline" href="/api/openapi.json" target="_blank" rel="noreferrer">
            OpenAPI 3.1
          </a>
          <a className="hover:underline" href="http://localhost:8000/docs" target="_blank" rel="noreferrer">
            Documentación de la API
          </a>
        </p>
      </div>
      {sees && <Viewer about={about} onPick={onPick} />}
      {!isReadOnly(user) && <Validator />}
    </div>
  );
}

function Viewer({ about, onPick }: { about: string; onPick: (ref: string) => void }) {
  const [text, setText] = useState(about);
  const policies = useApi<Policy[]>("/pas/policies", 15000);
  const { data, error } = useApi<Records>(about ? `/interop/cdr/cases/${encodeURIComponent(about)}` : null, 15000);
  const [index, setIndex] = useState(0);
  const at = Math.min(index, (data?.records.length ?? 1) - 1);
  const shown = data?.records[at];
  return (
    <Panel title="Ver un expediente o una póliza en CDR">
      <form
        className="flex flex-wrap items-end gap-2 px-4 py-3 text-sm"
        onSubmit={(e) => {
          e.preventDefault();
          setIndex(0);
          onPick(text.trim());
        }}
      >
        <label className="text-muted">
          Expediente o póliza
          <input
            type="search"
            list="cdr-policies"
            placeholder="POL-2026-1001"
            value={text}
            onChange={(e) => setText(e.target.value)}
            className={`mt-1 block w-64 ${FIELD}`}
          />
        </label>
        <datalist id="cdr-policies">
          {policies.data?.map((p) => (
            <option key={p.id} value={p.id}>
              {p.holder_name}
            </option>
          ))}
        </datalist>
        <Button type="submit" variant="primary" disabled={!text.trim()}>
          Ver
        </Button>
      </form>
      {error && <ErrorNote>{error}</ErrorNote>}
      {!about && <Empty>Elige una póliza de la lista o escribe la referencia de un expediente.</Empty>}
      {about && !data && !error && <Empty>Cargando…</Empty>}
      {data?.records.length === 0 && <Empty>Este expediente todavía no tiene nada que se pueda expresar en CDR.</Empty>}
      {data && shown && (
        <>
          <div className="px-4">
            <Tabs
              value={String(at)}
              onChange={(i) => setIndex(Number(i))}
              options={data.records.map((r, i) => {
                const same = data.records.filter((x) => x.entity === r.entity);
                return { id: String(i), label: same.length > 1 ? `${r.entity} ${same.indexOf(r) + 1}` : r.entity };
              })}
            />
          </div>
          <Code text={JSON.stringify(shown.data, null, 2)} label={`${shown.entity} de ${data.id}`} file={`${data.id}-${shown.entity}.json`} />
        </>
      )}
    </Panel>
  );
}

function Validator() {
  const { call } = useSession();
  const { busy, run } = useAction();
  const [entity, setEntity] = useState("Submission");
  const [text, setText] = useState("");
  const [found, setFound] = useState<{ valid: boolean; errors: string[] } | null>(null);
  const change = (fn: () => void) => {
    fn();
    setFound(null);
  };
  const validate = () =>
    run(async () => {
      let data: unknown;
      try {
        data = JSON.parse(text);
      } catch {
        setFound({ valid: false, errors: ["No es un JSON bien escrito"] });
        return;
      }
      setFound(await call("/interop/cdr/validate", "POST", { entity, data }));
    });
  return (
    <Panel title="Comprobar un JSON">
      <div className="space-y-3 px-4 py-3 text-sm">
        <label className="flex items-center gap-2 text-muted">
          Tiene que ser
          <select value={entity} onChange={(e) => change(() => setEntity(e.target.value))} className={FIELD}>
            {ENTITIES.map((x) => (
              <option key={x}>{x}</option>
            ))}
          </select>
        </label>
        <textarea
          aria-label="JSON que quieres comprobar"
          rows={8}
          spellCheck={false}
          value={text}
          onChange={(e) => change(() => setText(e.target.value))}
          className={`w-full font-mono text-xs ${FIELD}`}
        />
        <div className="flex flex-wrap items-center gap-3">
          <Button disabled={busy || !text.trim()} onClick={validate}>
            Comprobar
          </Button>
          <span className="text-muted">No guarda nada.</span>
        </div>
        <div role="status">
          {found?.valid && <p className="text-ok">Cumple el esquema {entity}.</p>}
          {found && !found.valid && (
            <ul className="list-disc space-y-1 pl-5 text-bad">
              {found.errors.map((e, i) => (
                <li key={i}>{e}</li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </Panel>
  );
}

"use client";

import { useEffect, useRef, useState } from "react";
import { day, num, when } from "@/lib/format";
import { useAction, useApi, useSession } from "@/lib/session";
import { Badge, Button, Cell, Empty, ErrorNote, Panel, Stat, Table } from "../ui";
import { Code } from "./code";
import { ACK, BLOCK, EVENT, type Batch, type BatchDetail, type Batches, type BlockKey } from "./model";

const FIELD = "mt-1 block rounded-md border border-line bg-surface px-2 py-1.5 text-ink";
const sum = (by: Partial<Record<BlockKey, number>>) => Object.values(by).reduce((a, b) => a + b, 0);
const perBlock = (by: Partial<Record<BlockKey, number>>) =>
  (Object.entries(by) as [BlockKey, number][]).map(([b, n]) => `${BLOCK[b]}: ${num(n)}`).join(" · ");

/** Los lotes para CIMA. Hoy el transporte es local: los ficheros quedan en `data/eiac`. */
export function EiacTab({ about, onClear }: { about: string; onClear: () => void }) {
  const { user, call } = useSession();
  const { busy, run } = useAction();
  const [filter, setFilter] = useState({ date: "", broker: "", block: "", status: "" });
  const [picked, setPicked] = useState<string | null>(null);
  const [retry, setRetry] = useState(false);
  const query = new URLSearchParams(Object.entries({ ...filter, subject: about }).filter(([, v]) => v)).toString();
  const { data, error, reload } = useApi<Batches>(`/interop/eiac/batches${query && `?${query}`}`, 5000);
  const senior = user.roles.some((r) => r.startsWith("senior_"));
  const last = data?.batches[0];
  const rejected = data ? sum(data.rejected) : 0;

  const execute = () =>
    run(async () => {
      const made = await call<{ batches: Batch[] }>("/interop/eiac/batches/run", "POST", { retry_rejected: retry });
      reload();
      const bad = made.batches.filter((b) => b.status === "REJECTED").length;
      if (!made.batches.length) return "No hay movimientos pendientes: no se ha creado ningún fichero";
      return `Lotes creados: ${num(made.batches.length)}${bad ? `, ${num(bad)} con errores` : ""}`;
    });
  const field = (name: keyof typeof filter) => ({
    value: filter[name],
    onChange: (e: { target: { value: string } }) => setFilter({ ...filter, [name]: e.target.value }),
    className: FIELD,
  });

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <p className="max-w-3xl text-sm text-muted">
          Cada noche, lo que ha cambiado se agrupa por bróker y bloque en ficheros EIAC. El envío a CIMA está simulado: los ficheros y su
          acuse se guardan en el servidor.
        </p>
        {senior && (
          <div className="flex flex-wrap items-center gap-3">
            {rejected > 0 && (
              <label className="flex items-center gap-1.5 text-sm">
                <input type="checkbox" checked={retry} onChange={(e) => setRetry(e.target.checked)} />
                Revisar también lo rechazado
              </label>
            )}
            <Button variant="primary" disabled={busy || !data?.configured} onClick={execute}>
              {busy ? "Exportando…" : "Ejecutar batch EIAC ahora"}
            </Button>
          </div>
        )}
      </div>
      {error && <ErrorNote>{error}</ErrorNote>}
      {data && !data.configured && <ErrorNote>Faltan los códigos de EIAC de la compañía. Se añaden en Reglas, en integraciones.yaml.</ErrorNote>}
      {data && (
        <div className="grid gap-3 sm:grid-cols-3">
          <Stat label="Pendientes de exportar" value={num(sum(data.pending))} hint={perBlock(data.pending)} />
          <Stat label="Rechazados por calidad" value={num(rejected)} hint={perBlock(data.rejected)} tone={rejected ? "bad" : undefined} />
          <Stat
            label={query ? "Último lote con este filtro" : "Último lote"}
            value={last ? day(last.date) : "–"}
            hint={last ? `${last.broker} · ${BLOCK[last.block]} · ${ACK[last.status]?.[0] ?? last.status}` : "Todavía no hay ninguno"}
          />
        </div>
      )}
      <Panel
        title="Lotes"
        aside={
          about && (
            <span className="flex items-center gap-2 text-sm">
              Solo los de {about}
              <Button onClick={onClear}>Ver todos</Button>
            </span>
          )
        }
      >
        <div className="flex flex-wrap gap-3 border-b border-line px-4 py-3 text-sm text-muted">
          <label>
            Fecha
            <input type="date" {...field("date")} />
          </label>
          <label>
            Bróker
            <input type="search" placeholder="BRK-ATLAS" {...field("broker")} />
          </label>
          <label>
            Bloque
            <select {...field("block")}>
              <option value="">Todos</option>
              {(Object.keys(data?.pending ?? BLOCK) as BlockKey[]).map((b) => (
                <option key={b} value={b}>
                  {BLOCK[b]}
                </option>
              ))}
            </select>
          </label>
          <label>
            Estado
            <select {...field("status")}>
              <option value="">Todos</option>
              <option value="ACCEPTED">Aceptado</option>
              <option value="REJECTED">Rechazado</option>
            </select>
          </label>
        </div>
        {!data && !error && <Empty>Cargando…</Empty>}
        {data?.batches.length === 0 && <Empty>No hay lotes aquí.</Empty>}
        {!!data?.batches.length && (
          <Table head={["Fecha", "Bróker", "Bloque", "Movimientos", "Estado", "Lote", ""]}>
            {data.batches.map((b) => (
              <tr key={b.id} className={b.id === picked ? "bg-brand-soft" : ""}>
                <Cell className="whitespace-nowrap">{day(b.date)}</Cell>
                <Cell>{b.broker}</Cell>
                <Cell>{BLOCK[b.block]}</Cell>
                <Cell>{num(b.movements)}</Cell>
                <Cell>
                  <Ack status={b.status} />
                </Cell>
                <Cell className="text-muted">{b.id}</Cell>
                <Cell>
                  <Button aria-label={`Ver el lote ${b.id}`} aria-pressed={b.id === picked} onClick={() => setPicked(b.id === picked ? null : b.id)}>
                    {b.id === picked ? "Cerrar" : "Ver"}
                  </Button>
                </Cell>
              </tr>
            ))}
          </Table>
        )}
      </Panel>
      {picked && <Detail key={picked} id={picked} />}
    </div>
  );
}

export const Ack = ({ status }: { status: string }) => {
  const [label, tone] = ACK[status] ?? [status, "idle" as const];
  return <Badge tone={tone}>{label}</Badge>;
};

function Detail({ id }: { id: string }) {
  const { data: b, error } = useApi<BatchDetail>(`/interop/eiac/batches/${encodeURIComponent(id)}`, 60000);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    box.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [b]);
  return (
    <div ref={box}>
      <Panel title={`Lote ${id}`} aside={b && <Ack status={b.status} />}>
        {error && <ErrorNote>{error}</ErrorNote>}
        {!b && !error && <Empty>Cargando…</Empty>}
        {b && (
          <>
            <div className="space-y-2 px-4 py-3 text-sm">
              <h3 className="font-semibold">Validación antes de entregar</h3>
              {b.errors.length === 0 ? (
                <p className="text-ok">Estructura, importes, fechas y referencias correctas. Ningún error.</p>
              ) : (
                <ul className="list-disc space-y-1 pl-5 text-bad">
                  {b.errors.map((e, i) => (
                    <li key={i}>
                      {e.level === 1 ? "Estructura" : "Calidad"}
                      {e.subject && ` de ${e.subject}`}: {e.message}
                    </li>
                  ))}
                </ul>
              )}
              <p className="text-muted">
                {b.run_by === "sistema" ? "Batch nocturno" : `Ejecutado por ${b.run_by}`}, {when(b.created_at)}. Fichero{" "}
                <code className="break-all">{b.path}</code>
              </p>
            </div>
            {b.events.length > 0 && (
              <Table head={["Movimiento", "Referencia", "Póliza", "Cuándo"]}>
                {b.events.map((e, i) => (
                  <tr key={i}>
                    <Cell>{EVENT[e.type] ?? e.type}</Cell>
                    <Cell>{e.subject}</Cell>
                    <Cell>{e.policy_id ?? "–"}</Cell>
                    <Cell className="whitespace-nowrap">{when(e.at)}</Cell>
                  </tr>
                ))}
              </Table>
            )}
            {b.xml && (
              <div className="border-t border-line">
                <Code text={b.xml} label="XML EIAC" file={`${id}.xml`} />
              </div>
            )}
          </>
        )}
      </Panel>
    </div>
  );
}

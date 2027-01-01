"use client";

import { num, when } from "@/lib/format";
import { useAction, useApi, useSession } from "@/lib/session";
import { Row } from "../case";
import { Badge, Button, Cell, Empty, ErrorNote, Panel, Table } from "../ui";
import { Ack } from "./eiac";
import { ACK, DIRECTION, EVENT, type Connector, type Connectors } from "./model";

const GUIDE = "https://github.com/ndsrf/AutoInsurance/blob/main/integraciones/AGENTS.md";
const STATE = {
  OK: ["Funciona", "ok"],
  FAILING: ["Falla", "bad"],
  UNUSED: ["Sin envíos todavía", "idle"],
} as const;

export function ConnectorsTab() {
  const { data, error, reload } = useApi<Connectors>("/interop/connectors", 5000);
  return (
    <div className="space-y-4">
      <p className="max-w-3xl text-sm text-muted">
        Servicios de la compañía o de sus brókeres que traducen entre su formato y el CDR. Se añaden con una versión nueva de las reglas,
        que aprueba Gobierno IA. Cómo se hace uno:{" "}
        <a className="font-semibold text-brand hover:underline" href={GUIDE} target="_blank" rel="noreferrer">
          integraciones/AGENTS.md
        </a>
        .
      </p>
      {error && <ErrorNote>{error}</ErrorNote>}
      {!data && !error && <Panel><Empty>Cargando…</Empty></Panel>}
      {data?.connectors.length === 0 && <Panel><Empty>{data.company_name} no tiene ningún conector.</Empty></Panel>}
      {data?.connectors.map((c) => <Card key={c.id} c={c} onRetry={reload} />)}
      {data?.eiac && (
        <Panel title={`Códigos EIAC de ${data.company_name}`}>
          <dl className="py-2">
            <Row label="Aseguradora">{data.eiac.entidad}</Row>
            <Row label="Mediadores">{pairs(data.eiac.mediadores)}</Row>
            <Row label="Ramos de la DGSFP">{pairs(data.eiac.ramos)}</Row>
          </dl>
        </Panel>
      )}
    </div>
  );
}

const pairs = (codes: Record<string, string>) =>
  Object.entries(codes)
    .map(([k, v]) => `${k}: ${v}`)
    .join(" · ") || "–";

function Card({ c, onRetry }: { c: Connector; onRetry: () => void }) {
  const { user, call } = useSession();
  const { busy, run } = useAction();
  const mayRetry = user.roles.some((r) => r.startsWith("senior_") || r === "ai_governance");
  const [label, tone] = STATE[c.state];
  const total = Object.entries(c.counts).map(([s, n]) => `${ACK[s]?.[0] ?? s}: ${num(n)}`);
  return (
    <Panel title={c.nombre} aside={<Badge tone={tone}>{label}</Badge>}>
      <p className="px-4 pt-3 text-sm text-muted">{c.descripcion}</p>
      <dl className="py-2">
        <Row label="Dirección">{DIRECTION[c.direccion]}</Row>
        <Row label="Servicio">
          <code className="break-all">{c.url}</code>
        </Row>
        <Row label="Brókeres">{c.brokers.join(", ") || "Todos"}</Row>
        {c.eventos.length > 0 && <Row label="Recibe">{c.eventos.map((e) => EVENT[e] ?? e).join(", ")}</Row>}
        {total.length > 0 && <Row label="Envíos">{total.join(" · ")}</Row>}
        <Row label="Código">{c.id}</Row>
      </dl>
      {c.recent.length > 0 && (
        <div className="border-t border-line">
          <Table head={["Último acuse", "Evento", "Referencia", "Resultado", "Detalle", ""]}>
            {c.recent.map((d) => (
              <tr key={d.id}>
                <Cell className="whitespace-nowrap">{when(d.at)}</Cell>
                <Cell>{EVENT[d.event] ?? d.event}</Cell>
                <Cell>{d.subject}</Cell>
                <Cell>
                  <Ack status={d.status} />
                </Cell>
                <Cell className="text-muted">
                  {d.detail || (d.reference ? `Su referencia: ${d.reference}` : "–")}
                  {d.next_at && d.attempts > 0 && ` Intentos: ${num(d.attempts)}. El siguiente, ${when(d.next_at)}.`}
                </Cell>
                <Cell>
                  {d.status === "REJECTED" && mayRetry && (
                    <Button
                      disabled={busy}
                      onClick={() =>
                        run(async () => {
                          await call(`/interop/deliveries/${d.id}/retry`, "POST");
                          onRetry();
                          return "En cola. Se vuelve a enviar en unos segundos";
                        })
                      }
                    >
                      Reintentar
                    </Button>
                  )}
                </Cell>
              </tr>
            ))}
          </Table>
        </div>
      )}
    </Panel>
  );
}

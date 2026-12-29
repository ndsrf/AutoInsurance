"use client";

import { Badge, Button, Cell, Empty, ErrorNote, PageTitle, Panel, Table } from "@/components/ui";
import { when } from "@/lib/format";
import { isReadOnly, useAction, useApi, useSession } from "@/lib/session";

interface Alert {
  key: string;
  severity: "AVISO" | "CRITICA";
  title: string;
  status: "OPEN" | "ACKNOWLEDGED";
  notifications: number;
  acknowledged_by: string | null;
  opened_at: string;
}

export default function Page() {
  const { user, call } = useSession();
  const alerts = useApi<Alert[]>("/alerts", 5000);
  const action = useAction();
  const acknowledge = (key: string) =>
    action.run(async () => {
      await call(`/alerts/${encodeURIComponent(key)}/ack`, "POST");
      await alerts.reload();
      return "Marcada como vista";
    });
  return (
    <>
      <PageTitle title="Alertas" />
      <p className="mb-3 text-sm text-muted">
        Hay una por situación y se cierra sola. Marcarla como vista detiene los recordatorios, salvo que empeore.
      </p>
      <Panel>
        {alerts.error && <ErrorNote>{alerts.error}</ErrorNote>}
        {alerts.data?.length === 0 && <Empty>No hay nada que atender.</Empty>}
        {!!alerts.data?.length && (
          <Table head={["Gravedad", "Qué pasa", "Desde", "Avisos", ""]}>
            {alerts.data.map((a) => (
              <tr key={a.key}>
                <Cell>
                  <Badge tone={a.severity === "CRITICA" ? "bad" : "warn"}>
                    {a.severity === "CRITICA" ? "Crítica" : "Aviso"}
                  </Badge>
                </Cell>
                <Cell>{a.title}</Cell>
                <Cell>{when(a.opened_at)}</Cell>
                <Cell>{a.notifications}</Cell>
                <Cell className="text-right">
                  {a.status === "OPEN" ? (
                    <Button disabled={action.busy || isReadOnly(user)} onClick={() => acknowledge(a.key)}>
                      Vista
                    </Button>
                  ) : (
                    <span className="text-muted">Vista por {a.acknowledged_by}</span>
                  )}
                </Cell>
              </tr>
            ))}
          </Table>
        )}
      </Panel>
    </>
  );
}

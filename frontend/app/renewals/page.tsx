"use client";

import Link from "next/link";
import { Badge, Button, Cell, Empty, ErrorNote, PageTitle, Panel, StatusBadge, Table } from "@/components/ui";
import { KIND, RENEWAL, day, eur, num, pct, signed } from "@/lib/format";
import { isReadOnly, useAction, useApi, useSession } from "@/lib/session";
import type { RenewalRow } from "@/lib/types";

export default function Page() {
  const { user, call } = useSession();
  const { busy, run } = useAction();
  const { data, error, reload } = useApi<{ search_days: number | null; renewals: RenewalRow[] }>("/renewals", 5000);
  const scan = () =>
    run(async () => {
      const { opened } = await call<{ opened: string[] }>("/renewals/scan", "POST");
      reload();
      return opened.length ? `Abiertas: ${opened.join(", ")}` : "No hay vencimientos nuevos";
    });

  return (
    <>
      <PageTitle title="Renovaciones">
        {!isReadOnly(user) && data?.search_days != null && (
          <Button disabled={busy} onClick={scan}>
            Buscar vencimientos ahora
          </Button>
        )}
      </PageTitle>
      {error && <ErrorNote>{error}</ErrorNote>}
      <Panel title="Pólizas que vencen">
        <p className="border-b border-line px-4 py-2 text-sm text-muted">
          {data?.search_days == null
            ? data && "Las reglas en vigor no dicen cómo se renueva: añade la sección «Renovaciones»."
            : `Se revisan solas ${data.search_days} días antes de vencer. Cambiar condiciones o no renovar lo decide siempre una persona.`}
        </p>
        {!data && !error && <Empty>Cargando…</Empty>}
        {data?.renewals.length === 0 && <Empty>Ninguna póliza vence pronto.</Empty>}
        {!!data?.renewals.length && (
          <Table head={["Póliza", "Vence", "Siniestros", "Prima", "Propuesta", "Estado", ""]}>
            {data.renewals.map((r) => (
              <tr key={r.case?.id ?? r.policy_id}>
                <Cell>
                  <span className="block font-semibold">{r.holder_name}</span>
                  <Link href={`/policies?id=${r.policy_id}`} className="text-xs text-brand underline">
                    {r.policy_id}
                  </Link>
                  <span className="text-xs text-muted"> · {KIND[r.lob]}</span>
                </Cell>
                <Cell className="whitespace-nowrap">
                  {day(r.effective_to)}
                  <span className="block text-xs text-muted">{r.days_left >= 0 ? `Quedan ${num(r.days_left)} días` : "Ya ha vencido"}</span>
                </Cell>
                <Cell>
                  {r.proposal ? num(r.proposal.claims.count) : "–"}
                  {!!r.proposal?.claims.count && (
                    <span className="block text-xs text-muted">{pct(r.proposal.claims.ratio)} de la prima</span>
                  )}
                </Cell>
                <Cell className="whitespace-nowrap">
                  {r.proposal ? (
                    <>
                      {r.proposal.premium === null ? "Sin calcular" : eur(r.proposal.premium)}
                      <span className="block text-xs text-muted">
                        Antes {eur(r.proposal.premium_before)}
                        {r.proposal.premium !== null && ` (${signed(r.proposal.premium / r.proposal.premium_before - 1)})`}
                      </span>
                    </>
                  ) : (
                    "–"
                  )}
                </Cell>
                <Cell>{r.proposal ? <Badge tone={RENEWAL[r.proposal.outcome][1]}>{RENEWAL[r.proposal.outcome][0]}</Badge> : "–"}</Cell>
                <Cell>{r.case ? <StatusBadge status={r.case.status} /> : "Sin revisar"}</Cell>
                <Cell>
                  {r.case && (
                    <Link href={`/underwriting?case=${r.case.id}`} className="text-brand underline">
                      Abrir {r.case.id}
                    </Link>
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

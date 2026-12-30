"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState, type ReactNode } from "react";
import { CaseHeader, DecisionForm, DocumentViewer, Fields, Reasons, Row, useFocus } from "@/components/case";
import { MissingData } from "@/components/broker-request";
import { useMyLimit } from "@/components/team";
import { CaseHistory } from "@/components/history";
import { AskCase } from "@/components/questions";
import {
  Badge,
  Button,
  Cell,
  Empty,
  ErrorNote,
  PageTitle,
  Panel,
  Stat,
  StatusBadge,
  Table,
  Tabs,
} from "@/components/ui";
import { NewerRules } from "@/components/rules/newer";
import { CHANNEL, STATUS, eur, num, show, when, type Tone } from "@/lib/format";
import { useAction, useApi, useSession } from "@/lib/session";
import type { CaseDetail, CaseRow, Fraud } from "@/lib/types";

type Tab = "claims" | "payouts" | "premiums";

interface Summary {
  day: string;
  used: number;
  automatic_count: number;
  daily_cap: number;
  max_auto_payout: number;
  kill_switch: boolean;
  deduplicated: number;
}

interface Transfer {
  id: string;
  idempotency_key: string;
  beneficiary: string;
  amount: number;
  replays: number;
  at: string;
}

interface Switch {
  agent_id: string;
  engaged: boolean;
}

const FRAUD: Record<Fraud["level"], [string, Tone]> = {
  GREEN: ["Verde", "ok"],
  AMBER: ["Ámbar", "warn"],
  RED: ["Rojo", "bad"],
};
const BANK: Record<string, [string, Tone]> = {
  CONFIRMED: ["Cobro confirmado", "ok"],
  IN_TRANSIT: ["En tránsito", "warn"],
  NOT_FOUND: ["Sin localizar", "bad"],
};

export default function Page() {
  return (
    <Suspense fallback={<p className="text-muted">Cargando…</p>}>
      <Operations />
    </Suspense>
  );
}

function Operations() {
  const router = useRouter();
  const query = useSearchParams();
  const param = query.get("tab");
  const asked = query.get("case");
  const tab: Tab = param === "payouts" || param === "premiums" ? param : "claims";
  const [picked, setPicked] = useState<string | null>(null);
  useEffect(() => setPicked(asked), [tab, asked]);

  const claims = useApi<CaseRow[]>("/cases?kind=CLAIM");
  const payouts = useApi<CaseRow[]>("/cases?kind=PAYOUT");
  const premiums = useApi<CaseRow[]>("/cases?kind=PREMIUM");
  const pending = (rows?: CaseRow[]) => rows?.filter((c) => c.status === "PENDING_REVIEW").length;
  const open = (id: string) => (
    <Button aria-label={`Abrir ${id}`} aria-pressed={id === picked} onClick={() => setPicked(id)}>
      Abrir
    </Button>
  );

  return (
    <div className="space-y-4">
      <PageTitle title="Claims y Finanzas" />
      <Tabs
        value={tab}
        onChange={(v) => {
          setPicked(null);
          router.replace(`/operations?tab=${v}`, { scroll: false });
        }}
        options={[
          { id: "claims", label: "Siniestros", count: pending(claims.data) },
          { id: "payouts", label: "Pagos", count: pending(payouts.data) },
          { id: "premiums", label: "Primas", count: pending(premiums.data) },
        ]}
      />

      {tab === "claims" && (
        <CaseTable
          title="Siniestros"
          source={claims}
          empty="Todavía no hay siniestros."
          head={["Siniestro", "Asegurado", "Importe", "Semáforo de fraude", "Estado", "Acción"]}
          row={(c) => (
            <>
              <Cell className="whitespace-nowrap">{c.id}</Cell>
              <Cell className="font-semibold">{c.title || "–"}</Cell>
              <Cell className="whitespace-nowrap">{eur(c.amount)}</Cell>
              <Cell>
                <FraudBadge fraud={c.fraud} />
              </Cell>
              <Cell>
                <StatusBadge status={c.status} />
              </Cell>
              <Cell>{open(c.id)}</Cell>
            </>
          )}
          picked={picked}
        />
      )}

      {tab === "payouts" && (
        <>
          <FinanceSummary />
          <CaseTable
            title="Órdenes de pago"
            source={payouts}
            empty="Todavía no hay órdenes de pago."
            head={["Siniestro", "Beneficiario e IBAN", "Importe", "Clave de idempotencia", "Estado", "Acción"]}
            row={(c) => (
              <>
                <Cell className="whitespace-nowrap">{c.payout?.claim_id ?? c.id}</Cell>
                <Cell>
                  <span className="font-semibold">{c.payout?.beneficiary ?? c.title}</span>
                  <span className="block text-xs whitespace-nowrap text-muted">{c.payout?.iban ?? "–"}</span>
                </Cell>
                <Cell className="whitespace-nowrap">{eur(c.amount)}</Cell>
                <Cell className="text-xs whitespace-nowrap">{c.payout?.idempotency_key ?? "–"}</Cell>
                <Cell>
                  <StatusBadge status={c.status} />
                  {c.status === "PENDING_REVIEW" && c.review && (
                    <span className="mt-1 block text-xs whitespace-nowrap text-muted">
                      {c.review.approvals.length} de {c.review.required} firmas
                    </span>
                  )}
                </Cell>
                <Cell>{open(c.id)}</Cell>
              </>
            )}
            picked={picked}
          />
          <Transfers />
        </>
      )}

      {tab === "premiums" && (
        <CaseTable
          title="Cobro de primas"
          source={premiums}
          empty="Todavía no hay justificantes de prima."
          head={["Referencia", "Canal y bróker", "Importe declarado", "Verificación bancaria", "Estado PAS", "Estado", "Acción"]}
          row={(c) => {
            const r = c.reconciliation;
            const bank = r ? (BANK[r.bank_status] ?? [r.bank_status, "idle" as Tone]) : null;
            return (
              <>
                <Cell className="whitespace-nowrap">
                  {c.id}
                  <span className="block text-xs text-muted">{c.title}</span>
                </Cell>
                <Cell>
                  {CHANNEL[c.channel] ?? c.channel}
                  <span className="block text-xs text-muted">{c.broker_id}</span>
                </Cell>
                <Cell className="whitespace-nowrap">{eur(r?.declared ?? c.amount)}</Cell>
                <Cell>
                  {bank ? <Badge tone={bank[1]}>{bank[0]}</Badge> : <Badge>Sin consultar</Badge>}
                  {!!r?.difference && (
                    <span className="mt-1 block text-xs font-semibold whitespace-nowrap text-bad">
                      Descuadre de {eur(r.difference)}
                    </span>
                  )}
                </Cell>
                <Cell>{c.pas_status && STATUS[c.pas_status] ? STATUS[c.pas_status][0] : "Pendiente"}</Cell>
                <Cell>
                  <StatusBadge status={c.status} />
                </Cell>
                <Cell>{open(c.id)}</Cell>
              </>
            );
          }}
          picked={picked}
        />
      )}

      {picked && <Detail key={picked} id={picked} onClose={() => setPicked(null)} />}
    </div>
  );
}

function FraudBadge({ fraud }: { fraud: Fraud | null | undefined }) {
  if (!fraud) return <Badge>Sin consultar</Badge>;
  const [label, tone] = FRAUD[fraud.level];
  return (
    <Badge tone={tone}>
      {label}, puntuación {num(fraud.score)}
    </Badge>
  );
}

function CaseTable({
  title,
  source,
  empty,
  head,
  row,
  picked,
}: {
  title: string;
  source: { data?: CaseRow[]; error?: string };
  empty: string;
  head: string[];
  row: (c: CaseRow) => ReactNode;
  picked: string | null;
}) {
  const { data, error } = source;
  return (
    <Panel title={title}>
      {error && <ErrorNote>{error}</ErrorNote>}
      {!data && !error && <Empty>Cargando…</Empty>}
      {data?.length === 0 && <Empty>{empty}</Empty>}
      {!!data?.length && (
        <div className="max-h-[60vh] overflow-y-auto">
          <Table head={head}>
            {data.map((c) => (
              <tr key={c.id} className={c.id === picked ? "bg-brand-soft" : ""}>
                {row(c)}
              </tr>
            ))}
          </Table>
        </div>
      )}
    </Panel>
  );
}

function FinanceSummary() {
  const { data: s, error } = useApi<Summary>("/finance/summary");
  return (
    <>
      {error && <ErrorNote>{error}</ErrorNote>}
      {!s && !error && <p className="text-sm text-muted">Cargando resumen…</p>}
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
        {s && (
          <>
            <Stat label="Umbral automático" value={eur(s.max_auto_payout)} hint="Por encima se requieren firmas" />
            <Stat
              label="Consumo del tope diario"
              value={eur(s.used)}
              tone={s.used >= s.daily_cap ? "bad" : undefined}
              hint={
                <>
                  de {eur(s.daily_cap)}
                  <progress
                    className="cap mt-1.5 block h-2 w-full overflow-hidden rounded-full"
                    aria-label={`Consumo del tope diario: ${eur(s.used)} de ${eur(s.daily_cap)}`}
                    max={s.daily_cap}
                    value={Math.min(s.used, s.daily_cap)}
                  />
                </>
              }
            />
            <Stat label="Pagos automáticos de hoy" value={num(s.automatic_count)} />
            <Stat label="Reintentos deduplicados" value={num(s.deduplicated)} hint="El banco no volvió a pagar" />
          </>
        )}
        <PayoutSwitch />
      </div>
    </>
  );
}

function PayoutSwitch() {
  const { user, call } = useSession();
  const { busy, run } = useAction();
  const { data, error, reload } = useApi<Switch[]>("/governance/kill-switches");
  const sw = data?.find((s) => s.agent_id === "finance-payout-agent");
  const limit = useMyLimit("PAYOUT");
  const able = sw && (user.roles.includes("ai_governance") || (limit > 0 && !sw.engaged));

  return (
    <Stat
      label="Kill Switch de pagos"
      tone={sw?.engaged ? "bad" : undefined}
      value={sw ? (sw.engaged ? "En pausa" : "Activo") : error ? "–" : "…"}
      hint={
        error ??
        (able && (
          <Button
            variant={sw.engaged ? "plain" : "danger"}
            disabled={busy}
            onClick={() =>
              run(async () => {
                await call(`/governance/kill-switches/${sw.agent_id}`, "PUT", { engaged: !sw.engaged });
                await reload();
                return sw.engaged ? "Pagos automáticos reactivados" : "Pagos automáticos en pausa";
              })
            }
          >
            {sw.engaged ? "Reactivar pagos" : "Pausar pagos"}
          </Button>
        ))
      }
    />
  );
}

function Transfers() {
  const { data, error } = useApi<Transfer[]>("/finance/transfers", 5000);
  return (
    <Panel title="Transferencias en el banco">
      {error && <ErrorNote>{error}</ErrorNote>}
      {!data && !error && <Empty>Cargando…</Empty>}
      {data?.length === 0 && <Empty>El banco todavía no ha ejecutado ninguna transferencia.</Empty>}
      {!!data?.length && (
        <div className="max-h-[50vh] overflow-y-auto">
          <Table head={["Id", "Beneficiario", "Importe", "Clave", "Reintentos deduplicados", "Fecha"]}>
            {data.map((t) => (
              <tr key={t.id}>
                <Cell className="whitespace-nowrap">{t.id}</Cell>
                <Cell>{t.beneficiary}</Cell>
                <Cell className="whitespace-nowrap">{eur(t.amount)}</Cell>
                <Cell className="text-xs whitespace-nowrap">{t.idempotency_key}</Cell>
                <Cell>{num(t.replays)}</Cell>
                <Cell className="whitespace-nowrap">{when(t.at)}</Cell>
              </tr>
            ))}
          </Table>
        </div>
      )}
    </Panel>
  );
}

function Detail({ id, onClose }: { id: string; onClose: () => void }) {
  const { users } = useSession();
  const { data: c, error, reload } = useApi<CaseDetail>(`/cases/${id}`);
  const [focus, setFocus] = useFocus(c);
  const ref = useRef<HTMLElement>(null);
  const loaded = !!c;
  useEffect(() => {
    ref.current?.scrollIntoView({ block: "start" });
  }, [loaded]);
  const name = (u: string) => users.find((x) => x.username === u)?.name ?? u;
  const hasDocument = !!(c?.document || c?.data.replies?.length);
  const { policy, coverage, fraud, payout, transfer, reconciliation: rec } = c?.data ?? {};

  return (
    <section ref={ref} aria-label={`Detalle de ${id}`} className="scroll-mt-4 space-y-4">
      <div className="flex justify-end">
        <Button onClick={onClose}>Cerrar detalle</Button>
      </div>
      {error && <ErrorNote>{error}</ErrorNote>}
      {!c && !error && (
        <Panel>
          <Empty>Cargando…</Empty>
        </Panel>
      )}
      {c && (
        <>
          <Panel>
            <CaseHeader c={c} />
          </Panel>
          <div className={`grid gap-4 ${hasDocument ? "lg:grid-cols-2" : ""}`}>
            {hasDocument && (
              <div className="min-w-0">
                <DocumentViewer c={c} focus={focus} onFocus={setFocus} />
              </div>
            )}
            <div className="min-w-0 space-y-4">
              <Reasons c={c} />
              <AskCase key={`ask-${c.id}`} c={c} onFocus={setFocus} />
              <MissingData key={c.id} c={c} onFocus={setFocus} reload={reload} />
              <NewerRules key={`rules-${c.id}`} c={c} reload={reload} />
              <DecisionForm c={c} reload={reload} />
              <Fields c={c} focus={focus} onFocus={setFocus} reload={reload} />
              {c.kind === "CLAIM" && (policy || coverage || fraud) && (
                <Panel title="Póliza, cobertura y fraude">
                  <dl className="py-2">
                    {policy && (
                      <>
                        <Row label="Póliza">{policy.id}</Row>
                        <Row label="Estado de la póliza">{STATUS[policy.status]?.[0] ?? policy.status}</Row>
                        {policy.effective_from && (
                          <Row label="Vigencia">
                            {show(policy.effective_from)} a {show(policy.effective_to)}
                          </Row>
                        )}
                      </>
                    )}
                    {coverage && (
                      <>
                        <Row label="Cobertura">{show(coverage.coverage)}</Row>
                        <Row label="Cubierto">{show(coverage.covered)}</Row>
                        <Row label="Franquicia">{eur(coverage.deductible)}</Row>
                        <Row label="Reclamado">{eur(coverage.claimed)}</Row>
                        <Row label="A pagar">{eur(coverage.payable)}</Row>
                      </>
                    )}
                    {fraud && (
                      <Row label="Semáforo de fraude">
                        <FraudBadge fraud={fraud} />
                      </Row>
                    )}
                  </dl>
                  {!!fraud?.alerts.length && (
                    <ul className="space-y-1.5 border-t border-line px-4 py-3 text-sm">
                      {fraud.alerts.map((a) => (
                        <li key={a} className="rounded-md bg-warn-soft px-3 py-1.5 text-warn">
                          {a}
                        </li>
                      ))}
                    </ul>
                  )}
                </Panel>
              )}
              {payout && (
                <Panel title="Datos del pago">
                  <dl className="py-2 break-all">
                    <Row label="Siniestro">{payout.claim_id}</Row>
                    <Row label="Beneficiario">{payout.beneficiary}</Row>
                    <Row label="IBAN">{payout.iban}</Row>
                    <Row label="Siniestro aprobado por">{name(payout.claim_approved_by)}</Row>
                    <Row label="Clave de idempotencia">{payout.idempotency_key}</Row>
                    <Row label="Transferencia">{transfer?.id ?? "Sin emitir"}</Row>
                  </dl>
                </Panel>
              )}
              {rec && (
                <Panel title="Conciliación">
                  <dl className="py-2">
                    <Row label="Declarado">{eur(rec.declared)}</Row>
                    <Row label="Esperado">{eur(rec.expected)}</Row>
                    <Row label="Recibido">{eur(rec.received)}</Row>
                    <Row label="Diferencia">{eur(rec.difference)}</Row>
                  </dl>
                </Panel>
              )}
              <CaseHistory id={c.id} policy={c.policy_id} />
            </div>
          </div>
        </>
      )}
    </section>
  );
}

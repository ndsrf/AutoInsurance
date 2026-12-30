"use client";

import Link from "next/link";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { ClosedByDay, type Day } from "@/components/closed-by-day";
import { Badge, Cell, Empty, ErrorNote, PageTitle, Panel, Stat, Table } from "@/components/ui";
import { KIND, eur, eur0, num, pct, timeLeft, when, type Tone } from "@/lib/format";
import { useApi, useSession } from "@/lib/session";

type AreaId = "UNDERWRITING" | "CLAIMS" | "FINANCE";

interface KindRow {
  kind: string;
  pending: number;
  received: number;
  closed: number;
  automatic: number;
  approved: number;
  rejected: number;
  not_taken: number;
  siu: number;
  amount: number;
  premium: number;
}

interface Person {
  username: string;
  name: string;
  title: string;
  in_team: boolean;
  available: boolean;
  load: number;
  open_cases: number;
  overdue: number;
  approved: number;
  rejected: number;
  siu: number;
}

interface Urgent {
  id: string;
  kind: string;
  title: string;
  amount: number | null;
  sla_due_at: string | null;
  assigned_to: string | null;
  reason: string | null;
  signed: number;
  required: number;
}

interface Summary {
  area: AreaId;
  areas: AreaId[];
  days: number;
  at: string;
  now: { pending: number; pending_amount: number; overdue: number; due_soon: number; unassigned: number; waiting_broker: number; offers: number };
  flow: {
    received: number;
    closed: number;
    automatic: number;
    automatic_rate: number | null;
    decided: number;
    median_seconds: number | null;
    on_time_rate: number | null;
  };
  daily: Day[];
  kinds: KindRow[];
  reasons: { reason: string; cases: number }[];
  people: Person[];
  /** Los cerró una persona, pero no consta quién: histórico de muestra. */
  unsigned: number;
  urgent: Urgent[];
  quality?: { override_rate: number; override_threshold: number; reviewed: number; pending: number; alert: boolean };
  fraud?: Record<"GREEN" | "AMBER" | "RED", number>;
  finance?: {
    cap: { used: number; daily_cap: number; automatic_count: number; kill_switch: boolean };
    second_signature: number;
    payouts_waiting: number;
    payouts_waiting_amount: number;
    paid_automatic: number;
    paid_signed: number;
    in_transit: number;
    in_transit_amount: number;
    premiums_waiting: number;
  };
}

const AREA: Record<AreaId, string> = { UNDERWRITING: "Suscripción", CLAIMS: "Siniestros", FINANCE: "Finanzas" };
const QUEUE: Record<AreaId, string> = {
  UNDERWRITING: "/underwriting",
  CLAIMS: "/operations?tab=claims",
  FINANCE: "/operations?tab=payouts",
};
const control = "rounded-md border border-line bg-surface px-2 py-1.5 text-ink";
const link = "font-semibold text-brand underline-offset-2 hover:underline";

const openIn = (c: Urgent) =>
  c.kind === "CLAIM" || c.kind === "PAYOUT" || c.kind === "PREMIUM"
    ? `/operations?tab=${{ CLAIM: "claims", PAYOUT: "payouts", PREMIUM: "premiums" }[c.kind]}&case=${encodeURIComponent(c.id)}`
    : `/underwriting?case=${encodeURIComponent(c.id)}`;

function duration(seconds: number | null) {
  if (seconds === null) return "–";
  if (seconds < 60) return "Menos de 1 min";
  const min = Math.round(seconds / 60);
  if (min < 60) return `${num(min)} min`;
  return min < 2880 ? `${Math.floor(min / 60)} h ${min % 60} min` : `${num(Math.round(min / 1440))} días`;
}

export default function Dashboard() {
  const { user } = useSession();
  // Al cambiar de persona no queda elegida el área de la anterior.
  return <Area key={user.username} />;
}

function Area() {
  const [area, setArea] = useState<AreaId | null>(null);
  const [days, setDays] = useState("30");
  const { data, error } = useApi<Summary>(`/dashboard?days=${days}${area ? `&area=${area}` : ""}`, 10000);
  // Mientras llega el periodo o el área nuevos se sigue viendo lo anterior, atenuado.
  const last = useRef<Summary | undefined>(undefined);
  useEffect(() => {
    if (data) last.current = data;
  }, [data]);
  const d = data ?? last.current;

  return (
    <div className="space-y-4">
      <PageTitle title={d ? `Resumen de ${AREA[d.area]}` : "Resumen del área"}>
        <div className="flex flex-wrap gap-3 text-sm text-muted">
          <label className="flex items-center gap-2">
            Periodo
            <select value={days} onChange={(e) => setDays(e.target.value)} className={control}>
              <option value="7">Últimos 7 días</option>
              <option value="30">Últimos 30 días</option>
            </select>
          </label>
          {d && d.areas.length > 1 && (
            <label className="flex items-center gap-2">
              Área
              <select value={area ?? d.area} onChange={(e) => setArea(e.target.value as AreaId)} className={control}>
                {d.areas.map((a) => (
                  <option key={a} value={a}>
                    {AREA[a]}
                  </option>
                ))}
              </select>
            </label>
          )}
        </div>
      </PageTitle>
      {error && <ErrorNote>{error}</ErrorNote>}
      {!d && !error && <Empty>Cargando…</Empty>}
      {d && (
        <div className={`space-y-4 ${data ? "" : "opacity-60"}`} aria-busy={!data}>
          <Now d={d} />
          <Period d={d} />
          <div className="grid gap-4 xl:grid-cols-2">
            <Urgents d={d} />
            <Panel title="Cerrados por día">
              {d.flow.closed ? <ClosedByDay days={d.daily} /> : <Empty>No se ha cerrado ningún expediente en el periodo.</Empty>}
            </Panel>
            <Reasons d={d} />
            <People d={d} />
          </div>
          <Kinds d={d} />
        </div>
      )}
    </div>
  );
}

function Row({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section>
      <h2 className="mb-2 text-sm font-semibold text-muted">{title}</h2>
      <div className="grid gap-3 sm:grid-cols-[repeat(auto-fit,minmax(14rem,1fr))]">{children}</div>
    </section>
  );
}

function Now({ d }: { d: Summary }) {
  const { now, finance: f } = d;
  return (
    <Row title="Ahora">
      <Stat
        label="Esperan una decisión"
        value={num(now.pending)}
        hint={
          <Link href={QUEUE[d.area]} className={link}>
            Abrir la cola
          </Link>
        }
      />
      <Stat
        label="Con el plazo vencido"
        value={num(now.overdue)}
        tone={now.overdue ? "bad" : undefined}
        hint={now.due_soon ? `Otros ${num(now.due_soon)} vencen en menos de una hora` : "Ninguno vence en la próxima hora"}
      />
      {d.area === "UNDERWRITING" && (
        <Stat
          label="Sin asignar"
          value={num(now.unassigned)}
          tone={now.unassigned ? "bad" : undefined}
          hint={now.unassigned ? "Nadie disponible tiene límite suficiente" : "Todos tienen responsable"}
        />
      )}
      {!f && <Stat label="Esperando al bróker" value={num(now.waiting_broker)} hint="Con datos pedidos y sin contestar" />}
      {d.area === "UNDERWRITING" && <Stat label="Ofertas sin contestar" value={num(now.offers)} hint="La póliza se emite si las aceptan" />}
      {d.area === "CLAIMS" && (
        <Stat label="Importe pendiente" value={eur0(now.pending_amount)} hint="Suma de los siniestros que esperan una decisión" />
      )}
      {f && (
        <>
          <Stat
            label="Pagos a falta de la segunda firma"
            value={num(f.second_signature)}
            hint={`${num(f.payouts_waiting)} ${f.payouts_waiting === 1 ? "pago espera" : "pagos esperan"} firma, por ${eur0(f.payouts_waiting_amount)}`}
          />
          <Stat
            label="Cobros en tránsito"
            value={num(f.in_transit)}
            hint={`Por ${eur0(f.in_transit_amount)}. ${num(f.premiums_waiting)} ${f.premiums_waiting === 1 ? "espera" : "esperan"} una decisión`}
          />
          <Stat
            label="Tope diario de pagos automáticos"
            value={eur(f.cap.used)}
            tone={f.cap.used >= f.cap.daily_cap || f.cap.kill_switch ? "bad" : undefined}
            hint={
              <>
                {f.cap.kill_switch ? "Pagos automáticos en pausa. " : ""}de {eur0(f.cap.daily_cap)} para hoy
                <progress
                  className="cap mt-1.5 block h-2 w-full overflow-hidden rounded-full"
                  aria-label={`Consumo del tope diario: ${eur(f.cap.used)} de ${eur(f.cap.daily_cap)}`}
                  max={f.cap.daily_cap}
                  value={Math.min(f.cap.used, f.cap.daily_cap)}
                />
              </>
            }
          />
        </>
      )}
    </Row>
  );
}

function Period({ d }: { d: Summary }) {
  const { flow, quality: q, finance: f } = d;
  const total = (key: "amount" | "premium") => d.kinds.reduce((sum, k) => sum + k[key], 0);
  const [claims, premiums] = ["CLAIM", "PREMIUM"].map((kind) => d.kinds.find((k) => k.kind === kind));
  return (
    <Row title={`En los últimos ${d.days} días`}>
      <Stat
        label="Decididos sin intervención"
        value={flow.automatic_rate === null ? "–" : pct(flow.automatic_rate)}
        hint={`${num(flow.automatic)} de ${num(flow.closed)} cerrados; ${num(flow.received)} recibidos`}
      />
      <Stat
        label="Tiempo hasta decidir"
        value={duration(flow.median_seconds)}
        hint={
          flow.on_time_rate === null
            ? "Nadie ha decidido ninguno todavía"
            : `Mediana de ${num(flow.decided)} en cola; ${pct(flow.on_time_rate)} en plazo`
        }
      />
      {d.area === "UNDERWRITING" && (
        <Stat label="Prima aprobada" value={eur0(total("premium"))} hint="Prima anual, más la variación de los suplementos" />
      )}
      {q && (
        <Stat
          label="Desacuerdo en la inspección aleatoria"
          value={q.reviewed ? pct(q.override_rate, 1) : "–"}
          tone={q.alert ? "bad" : undefined}
          hint={
            <>
              {num(q.reviewed)} revisados en 30 días.{" "}
              <Link href="/qa" className={link}>
                {num(q.pending)} por revisar
              </Link>
            </>
          }
        />
      )}
      {d.area === "CLAIMS" && (
        <>
          <Stat
            label="Importe aprobado"
            value={eur0(total("amount"))}
            hint={claims?.approved ? `${eur0(claims.amount / claims.approved)} de media por siniestro` : "Ningún siniestro aprobado"}
          />
        </>
      )}
      {d.fraud && (
        <Stat
          label="Semáforo de fraude"
          value={
            <span className="flex flex-wrap gap-1.5 py-1">
              {(
                [
                  ["GREEN", "verde", "ok"],
                  ["AMBER", "ámbar", "warn"],
                  ["RED", "rojo", "bad"],
                ] as [keyof typeof d.fraud, string, Tone][]
              ).map(([level, name, tone]) => (
                <Badge key={level} tone={tone}>
                  {num(d.fraud![level])} en {name}
                </Badge>
              ))}
            </span>
          }
          hint={`${num(claims?.siu ?? 0)} ${claims?.siu === 1 ? "derivado" : "derivados"} a SIU, de ${num(claims?.closed ?? 0)} cerrados`}
        />
      )}
      {f && (
        <>
          <Stat
            label="Pagado"
            value={eur0(f.paid_automatic + f.paid_signed)}
            hint={`${eur0(f.paid_automatic)} automático y ${eur0(f.paid_signed)} con dos firmas`}
          />
          <Stat
            label="Primas cobradas"
            value={eur0(premiums?.amount ?? 0)}
            hint={`${num(premiums?.approved ?? 0)} conciliadas y ${num(premiums?.rejected ?? 0)} rechazadas`}
          />
        </>
      )}
    </Row>
  );
}

function Urgents({ d }: { d: Summary }) {
  return (
    <Panel title="Lo más urgente">
      {d.urgent.length === 0 && <Empty>No hay nada pendiente de decisión.</Empty>}
      <ul className="divide-y divide-line">
        {d.urgent.map((c) => {
          const late = !!c.sla_due_at && new Date(c.sla_due_at).getTime() <= Date.now();
          return (
            <li key={c.id} className="flex items-start justify-between gap-4 px-4 py-2.5 text-sm">
              <div className="min-w-0">
                <Link href={openIn(c)} className={link}>
                  {c.title || c.id}
                </Link>
                <p className="text-xs text-muted">
                  {c.id} · {KIND[c.kind] ?? c.kind} · {eur0(c.amount)}
                </p>
                {c.reason && <p className="mt-0.5 line-clamp-1 text-xs">{c.reason}</p>}
              </div>
              <div className="shrink-0 text-right text-xs">
                <p className={`font-semibold ${late ? "text-bad" : "text-warn"}`}>
                  {late ? `Venció el ${when(c.sla_due_at)}` : c.sla_due_at ? `Quedan ${timeLeft(c.sla_due_at)}` : "Sin plazo"}
                </p>
                <p className="mt-0.5 text-muted">
                  {d.area === "UNDERWRITING"
                    ? (c.assigned_to ?? "Sin asignar")
                    : c.required > 1 && `${c.signed} de ${c.required} firmas`}
                </p>
              </div>
            </li>
          );
        })}
      </ul>
    </Panel>
  );
}

function Kinds({ d }: { d: Summary }) {
  const money = d.area === "UNDERWRITING" ? "premium" : "amount";
  const siu = d.area === "CLAIMS";
  return (
    <Panel title={d.area === "UNDERWRITING" ? "Por ramo" : "Por trámite"}>
      {d.kinds.length === 0 && <Empty>Sin expedientes en el periodo.</Empty>}
      {d.kinds.length > 0 && (
        <Table
          head={[
            d.area === "UNDERWRITING" ? "Ramo" : "Trámite",
            "Pendientes",
            "Recibidos",
            "Aprobados",
            "Rechazados",
            ...(money === "premium" ? ["Sin aceptar"] : []),
            ...(siu ? ["SIU"] : []),
            "Sin intervención",
            money === "premium" ? "Prima" : "Importe",
          ]}
        >
          {d.kinds.map((k) => (
            <tr key={k.kind}>
              <Cell className="font-semibold">{KIND[k.kind] ?? k.kind}</Cell>
              <Cell>{num(k.pending)}</Cell>
              <Cell>{num(k.received)}</Cell>
              <Cell>{num(k.approved)}</Cell>
              <Cell>{num(k.rejected)}</Cell>
              {money === "premium" && <Cell>{num(k.not_taken)}</Cell>}
              {siu && <Cell>{num(k.siu)}</Cell>}
              <Cell>{k.closed ? pct(k.automatic / k.closed) : "–"}</Cell>
              <Cell className="whitespace-nowrap">{eur0(k[money])}</Cell>
            </tr>
          ))}
        </Table>
      )}
    </Panel>
  );
}

function Reasons({ d }: { d: Summary }) {
  const shown = d.reasons.slice(0, 7);
  const most = shown[0]?.cases ?? 1;
  return (
    <Panel title="Por qué llegan a una persona">
      {shown.length === 0 && <Empty>Ningún expediente ha pasado a una persona en el periodo.</Empty>}
      {shown.length > 0 && (
        <>
          <ul className="space-y-2.5 px-4 py-3 text-sm">
            {shown.map((r) => (
              <li key={r.reason}>
                <span className="block">{r.reason}</span>
                <span className="mt-1 flex items-center gap-2">
                  <span className="h-2.5 rounded-r bg-people" style={{ width: `${(r.cases / most) * 85}%` }} />
                  <span className="text-xs font-semibold">{num(r.cases)}</span>
                </span>
              </li>
            ))}
          </ul>
          <p className="border-t border-line px-4 py-2 text-xs text-muted">
            Expedientes con cada motivo. Uno puede tener varios.
            {d.reasons.length > shown.length && ` Hay otros ${num(d.reasons.length - shown.length)} motivos menos frecuentes.`}
          </p>
        </>
      )}
    </Panel>
  );
}

function People({ d }: { d: Summary }) {
  const spread = d.area === "UNDERWRITING";
  const siu = d.area === "CLAIMS";
  return (
    <Panel
      title="El equipo"
      aside={
        <Link href="/team" className={`text-sm ${link}`}>
          Ver límites
        </Link>
      }
    >
      <Table
        head={[
          "Persona",
          ...(spread ? ["Pendientes", "Vencidos", "Carga"] : []),
          d.area === "FINANCE" ? "Firmas y cobros" : "Aprobaciones",
          "Rechazos",
          ...(siu ? ["A SIU"] : []),
        ]}
      >
        {d.people.map((p) => (
          <tr key={p.username}>
            <Cell>
              <span className="font-semibold">{p.name}</span>{" "}
              {!p.in_team ? <Badge>Ya no está en el equipo</Badge> : spread && !p.available && <Badge>No disponible</Badge>}
              <span className="block text-xs text-muted">{p.title}</span>
            </Cell>
            {spread && (
              <>
                <Cell>{num(p.open_cases)}</Cell>
                <Cell className={p.overdue ? "font-semibold text-bad" : ""}>{num(p.overdue)}</Cell>
                <Cell>{num(p.load)}</Cell>
              </>
            )}
            <Cell>{num(p.approved)}</Cell>
            <Cell>{num(p.rejected)}</Cell>
            {siu && <Cell>{num(p.siu)}</Cell>}
          </tr>
        ))}
      </Table>
      <p className="border-t border-line px-4 py-2 text-xs text-muted">
        Decisiones de los últimos {d.days} días. {spread ? "Lo pendiente es de ahora." : "La cola es de todo el equipo."}
        {d.unsigned > 0 &&
          ` Otros ${num(d.unsigned)} expedientes del histórico de muestra no dicen quién los decidió.`}
      </p>
    </Panel>
  );
}

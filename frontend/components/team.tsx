"use client";

import { useState } from "react";
import { KIND, eur0, num } from "@/lib/format";
import { useAction, useApi, useSession } from "@/lib/session";
import type { Area, CaseDetail, User } from "@/lib/types";
import { Button, Panel } from "./ui";

const NOT_LOBS = ["CLAIM", "PAYOUT", "PREMIUM"];
const COLUMN: Record<Area, string> = { CLAIM: "Siniestros", PAYOUT: "Pagos", PREMIUM: "Primas" };

export interface Member {
  username: string;
  name: string;
  title: string;
  senior: boolean;
  available: boolean;
  /** Solo las áreas de su rol. */
  limits: Partial<Record<Area, number>>;
  load: number;
  open_cases: number;
}

export interface Team {
  members: Member[];
  unassigned: number;
  /** Las del producto y las de los Ramos configurables en vigor, en orden. */
  areas: { area: Area; label: string; line: boolean }[];
}

export const areaLabel = (team: Team | undefined, area: Area) =>
  COLUMN[area] ?? team?.areas.find((a) => a.area === area)?.label ?? KIND[area] ?? area;
export const isSenior = (user: User) => user.roles.includes("senior_underwriter");
export const limitText = (v: number) => (v > 0 ? `Hasta ${eur0(v)}` : "Sin autorización");

// Sin ramo conocido (póliza sin localizar) cuenta el mayor límite de la persona, como en el servidor.
const limitIn = (m: Member, area: Area | null | undefined) =>
  area ? (m.limits[area] ?? 0) : Math.max(0, ...Object.entries(m.limits).map(([a, v]) => (NOT_LOBS.includes(a) ? 0 : (v ?? 0))));

/** Autorización de quien ha entrado, para no ofrecerle lo que el servidor va a negarle. */
export function useMyLimit(area: Area | null | undefined) {
  const { user } = useSession();
  const team = useApi<Team>("/team", 15000);
  const mine = team.data?.members.find((m) => m.username === user.username);
  return mine ? limitIn(mine, area) : 0;
}

/** En las colas sin reparto, quién llega al importe. Sin datos si quien mira es de otra área. */
export function useSharedQueue(c: CaseDetail) {
  const { user } = useSession();
  const review = c.data.review;
  const shared = c.kind === "CLAIM" || c.kind === "PAYOUT" || c.kind === "PREMIUM";
  const team = useApi<Team>(shared ? "/team" : null, 15000);
  const area = c.kind as Area;
  const people = shared ? team.data?.members.filter((m) => m.limits[area] !== undefined) : undefined;
  if (!people?.length) return null;
  const amount = review?.amount ?? c.amount ?? 0;
  const mine = people.find((m) => m.username === user.username);
  return {
    amount,
    limit: mine && limitIn(mine, area),
    able: people.filter(
      (m) =>
        limitIn(m, area) > 0 &&
        limitIn(m, area) >= amount &&
        !review?.approvals.some((a) => a.action === "APPROVE" && a.sub === m.username),
    ),
  };
}

/** Quién lleva el expediente. Un sénior autorizado en el ramo puede pasárselo a otra persona. */
export function Assignment({ c, reload }: { c: CaseDetail; reload: () => void }) {
  const { user, call } = useSession();
  const { busy, run } = useAction();
  const [open, setOpen] = useState(false);
  const [to, setTo] = useState("");
  const [reason, setReason] = useState("");
  const review = c.data.review;
  const waiting = c.status === "PENDING_REVIEW" || c.status === "WAITING_BROKER";
  const spread = waiting && review?.assignee !== undefined;
  const senior = isSenior(user);
  const team = useApi<Team>(spread && senior ? "/team" : null, 5000);
  if (!spread) return null;

  const { area = null, amount = 0, assignee, approvals } = review;
  const limit = (m: Member) => limitIn(m, area);
  const mine = team.data?.members.find((m) => m.username === user.username);
  const others = (team.data?.members ?? []).filter(
    (m) =>
      m.available &&
      limit(m) > 0 &&
      limit(m) >= amount &&
      m.username !== assignee?.sub &&
      !approvals.some((a) => a.sub === m.username),
  );

  const send = () =>
    run(async () => {
      await call(`/cases/${c.id}/assignee`, "POST", { to: to || null, reason });
      setOpen(false);
      setTo("");
      setReason("");
      setTimeout(reload, 500);
      return `${c.id} reasignado`;
    });

  return (
    <Panel
      title="Responsable"
      aside={
        senior &&
        !!mine &&
        limit(mine) > 0 && (
          <Button aria-expanded={open} onClick={() => setOpen(!open)}>
            {open ? "Cancelar" : assignee ? "Reasignar" : "Asignar"}
          </Button>
        )
      }
    >
      <div className="space-y-3 px-4 py-3 text-sm">
        <p className={assignee ? "font-medium" : "rounded-md bg-warn-soft px-3 py-1.5 text-warn"}>
          {assignee?.name ?? "Sin asignar: nadie disponible tiene límite suficiente."}
        </p>
        <p className="text-xs text-muted">
          Hace falta autorización {area ? `en ${areaLabel(team.data, area)}` : "de suscripción"} para {eur0(amount)}.
        </p>
        {open && (
          <form
            aria-label="Reasignar expediente"
            className="space-y-2 border-t border-line pt-3"
            onSubmit={(e) => {
              e.preventDefault();
              send();
            }}
          >
            <label className="block">
              <span className="text-muted">Pasa a</span>
              <select
                value={to}
                onChange={(e) => setTo(e.target.value)}
                className="mt-1 w-full rounded-md border border-line bg-surface px-2 py-1.5"
              >
                <option value="">Quien tenga menos carga</option>
                {others.map((m) => (
                  <option key={m.username} value={m.username}>
                    {m.name}, carga {num(m.load)}
                  </option>
                ))}
              </select>
            </label>
            <label className="block">
              <span className="text-muted">Motivo</span>
              <input
                required
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                className="mt-1 w-full rounded-md border border-line px-2 py-1.5"
              />
            </label>
            {others.length === 0 && (
              <p className="text-warn">Ninguna otra persona disponible puede llevarlo ahora.</p>
            )}
            <Button type="submit" variant="primary" disabled={busy || !reason.trim() || others.length === 0}>
              Guardar
            </Button>
          </form>
        )}
      </div>
    </Panel>
  );
}

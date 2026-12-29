"use client";

import { useState } from "react";
import { KIND, eur0, num } from "@/lib/format";
import { useAction, useApi, useSession } from "@/lib/session";
import type { CaseDetail, User } from "@/lib/types";
import { Button, Panel } from "./ui";

export type Lob = "PROPERTY" | "LIFE";
export const LOBS: Lob[] = ["PROPERTY", "LIFE"];

export interface Member {
  username: string;
  name: string;
  title: string;
  senior: boolean;
  available: boolean;
  limits: Record<Lob, number>;
  load: number;
  open_cases: number;
}

export interface Team {
  members: Member[];
  unassigned: number;
}

export const isSenior = (user: User) => user.roles.includes("senior_underwriter");
export const limitText = (v: number) => (v > 0 ? `Hasta ${eur0(v)}` : "Sin autorización");

/** Autorización de quien ha entrado, para no ofrecerle lo que el servidor va a negarle. */
export function useMyLimit(lob: Lob | null | undefined) {
  const { user } = useSession();
  const team = useApi<Team>(user.roles.includes("underwriter") ? "/team" : null, 15000);
  const mine = team.data?.members.find((m) => m.username === user.username)?.limits;
  if (!mine) return 0;
  return lob ? mine[lob] : Math.max(...LOBS.map((l) => mine[l]));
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

  const { lob = null, amount = 0, assignee, approvals } = review;
  // Sin ramo conocido (póliza sin localizar) cuenta el mayor límite de la persona, como en el servidor.
  const limit = (m: Member) => (lob ? m.limits[lob] : Math.max(...LOBS.map((l) => m.limits[l])));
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
          Hace falta autorización {lob ? `en ${KIND[lob]}` : "de suscripción"} para {eur0(amount)}.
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

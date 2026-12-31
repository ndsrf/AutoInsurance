"use client";

import Link from "next/link";
import { KIND, show, when } from "@/lib/format";
import { isReadOnly, useAction, useSession } from "@/lib/session";
import { Badge } from "../ui";
import { CAUSE, type Cause, type Correction, type Group } from "./model";

export function usePerson() {
  const { users } = useSession();
  return (u: string) => users.find((x) => x.username === u)?.name ?? u;
}

export function CorrectionList({
  rows,
  group,
  onSaid,
}: {
  rows: Correction[];
  group?: Group;
  onSaid?: () => Promise<void>;
}) {
  const { user, call } = useSession();
  const { busy, run } = useAction();
  const person = usePerson();
  // Solo se sabe cuáles se reservaron cuando la IA ya ha estudiado las otras.
  const split = rows.some((c) => c.studied);
  const results = new Map(group?.draft?.exam?.results.map((r) => [r.id, r]));
  const canSay = !!onSaid && !isReadOnly(user) && user.screens.includes("/readings");

  const say = (c: Correction, cause: Cause) =>
    run(async () => {
      await call(`/learning/corrections/${c.id}/cause`, "POST", { cause });
      await onSaid?.();
      return "Motivo anotado";
    });

  return (
    <ul className="divide-y divide-line">
      {rows.map((c) => {
        const result = results.get(c.id);
        return (
          <li key={c.id} className="space-y-1 px-4 py-2.5 text-sm">
            <p className="flex flex-wrap items-center gap-2">
              <span className="font-medium">
                {c.label} · {KIND[c.kind] ?? c.kind}
              </span>
              {c.case_id && (user.screens.includes("/readings") ? (
                <Link href="/readings" className="text-brand underline">
                  {c.case_id}
                </Link>
              ) : (
                <span>{c.case_id}</span>
              ))}
              {split && c.teaches && (
                <Badge tone={c.studied ? "info" : "warn"}>{c.studied ? "La estudió la IA" : "Reservada para el examen"}</Badge>
              )}
              {result && (
                <Badge tone={result.after ? "ok" : "bad"}>
                  {result.after ? "La acierta con el cambio" : "La falla con el cambio"}
                </Badge>
              )}
            </p>
            {c.case_id && (
              <p className="break-words">
                La IA leyó <strong>{show(c.read)}</strong>. Lo correcto es <strong>{show(c.right)}</strong>.
              </p>
            )}
            <p className="text-xs text-muted">
              {person(c.by)}, {when(c.at)}. {c.cause ? CAUSE[c.cause] : "Sin motivo"}.{c.obstacle && ` ${c.obstacle}.`}
            </p>
            {!c.cause && canSay && c.case_id && (
              <label className="flex flex-wrap items-center gap-2">
                <span className="text-muted">¿Por qué se corrigió?</span>
                <select
                  aria-label={`Motivo de la corrección de ${c.label} en ${c.case_id}`}
                  value=""
                  disabled={busy}
                  onChange={(e) => say(c, e.target.value as Cause)}
                  className="max-w-full rounded-md border border-line bg-surface px-2 py-1"
                >
                  <option value="" disabled>
                    Elige un motivo
                  </option>
                  {Object.entries(CAUSE).map(([id, label]) => (
                    <option key={id} value={id}>
                      {label}
                    </option>
                  ))}
                </select>
              </label>
            )}
          </li>
        );
      })}
    </ul>
  );
}

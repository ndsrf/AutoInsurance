"use client";

import { useState } from "react";
import { num, when } from "@/lib/format";
import { useAction, useSession } from "@/lib/session";
import type { CaseDetail, Evidence, FieldSpec } from "@/lib/types";
import { display, useCanReview, type Focus } from "./case";
import { Button, Panel } from "./ui";

const EXPECTED: Record<string, string> = {
  money: "Importe en euros",
  int: "Número entero",
  number: "Número",
  date: "dd/mm/aaaa",
};
const FIELD = "w-full rounded-md border border-line bg-surface px-2 py-1";

/** Lo que falta para decidir: escribirlo, pedirlo al bróker o elegir entre dos valores. */
export function MissingData({
  c,
  onFocus,
  reload,
}: {
  c: CaseDetail;
  onFocus: (f: Focus) => void;
  reload: () => void;
}) {
  const { call } = useSession();
  const { busy, run } = useAction();
  const able = useCanReview(c);
  const [values, setValues] = useState<Record<string, string>>({});
  // Marcado por la persona; lo que no está en el documento viene marcado de entrada.
  const [picked, setPicked] = useState<Record<string, boolean>>({});
  const [message, setMessage] = useState("");

  const { review, request, extraction: ex } = c.data;
  const waiting = c.status === "WAITING_BROKER";
  if (!ex || !review?.gaps || (c.status !== "PENDING_REVIEW" && !waiting)) return null;
  const { ask, look } = review.gaps;
  const specs = c.field_specs.filter((s) => ask.includes(s.name) || look.includes(s.name));
  const conflicts = c.field_specs.filter((s) => ex.conflicts?.[s.name]);
  if (!waiting && specs.length === 0 && conflicts.length === 0) return null;

  const asked = specs.filter((s) => picked[s.name] ?? ask.includes(s.name)).map((s) => s.name);
  const typed = Object.entries(values).filter(([name, v]) => v.trim() && specs.some((s) => s.name === name));

  const correct = (fields: Record<string, string>) =>
    run(async () => {
      await call(`/cases/${c.id}/corrections`, "POST", { fields });
      setValues({});
      setTimeout(reload, 1200);
      return "Datos guardados. Se recalculan el riesgo y la decisión.";
    });

  const send = () =>
    run(async () => {
      await call(`/cases/${c.id}/decision`, "POST", {
        action: "REQUEST_INFO",
        justification: message,
        fields: asked,
      });
      setMessage("");
      setPicked({});
      setTimeout(reload, 500);
      return "Petición enviada al bróker";
    });

  const see = (e: Evidence | undefined) =>
    e?.page && (
      <button
        type="button"
        className="font-medium text-brand underline"
        onClick={() => onFocus({ page: e.page ?? 1, quote: e.quote, source: e.source })}
      >
        Ver en el documento
      </button>
    );

  const input = (s: FieldSpec) => {
    const props = {
      "aria-label": s.label,
      value: values[s.name] ?? "",
      className: FIELD,
    };
    const set = (v: string) => setValues({ ...values, [s.name]: v });
    const options = s.options?.length ? s.options : s.type === "bool" ? ["sí", "no"] : null;
    return options ? (
      <select {...props} title={s.question || undefined} onChange={(ev) => set(ev.target.value)}>
        <option value="">Sin contestar</option>
        {options.map((o) => (
          <option key={o} value={o}>
            {o.charAt(0).toUpperCase() + o.slice(1)}
          </option>
        ))}
      </select>
    ) : (
      <input {...props} placeholder={EXPECTED[s.type] ?? "Escríbelo si lo sabes"} onChange={(ev) => set(ev.target.value)} />
    );
  };

  return (
    <Panel title={specs.length > 0 ? "Datos que faltan" : conflicts.length > 0 ? "Datos que no coinciden" : "Petición al bróker"}>
      <div className="space-y-3 p-4 text-sm">
        {waiting && request && (
          <div className="rounded-md bg-brand-soft px-3 py-2">
            <p>
              Petición {request.automatic ? "automática" : "enviada por una persona"} del {when(request.at)}. Si no contesta
              antes del {when(request.due_at)}, vuelve a la cola.
            </p>
            <details className="mt-1">
              <summary className="cursor-pointer font-medium text-brand">Ver el mensaje</summary>
              <p className="mt-1 whitespace-pre-line">{request.text}</p>
            </details>
          </div>
        )}
        {conflicts.map((s) => {
          const mine = ex.fields[s.name];
          const theirs = ex.conflicts?.[s.name];
          return (
            <div key={s.name} role="group" aria-label={`Elegir ${s.label}`} className="rounded-md bg-warn-soft px-3 py-2">
              <p className="font-medium">{s.label}: hay dos valores. ¿Cuál vale?</p>
              <div className="mt-1.5 grid gap-2 sm:grid-cols-2">
                {[
                  { from: "Teníamos", e: mine },
                  { from: "Dice el bróker", e: theirs },
                ].map(({ from, e }) => (
                  <div key={from} className="min-w-0 space-y-1">
                    <p className="text-xs text-muted">{from}</p>
                    <Button
                      className="w-full break-words"
                      disabled={busy || !able}
                      onClick={() => correct({ [s.name]: String(e?.value) })}
                    >
                      {display(s, e)}
                    </Button>
                    <p className="text-xs">{see(e)}</p>
                  </div>
                ))}
              </div>
            </div>
          );
        })}
        {specs.length > 0 && (
          <ul className="space-y-3">
            {specs.map((s) => {
              const e = ex.fields[s.name];
              const maybe = look.includes(s.name);
              return (
                <li key={s.name} className="grid gap-1.5 sm:grid-cols-[minmax(0,1fr)_9rem] sm:gap-3">
                  <div className="min-w-0">
                    <p className="font-medium">{s.label}</p>
                    <p className={`text-xs ${maybe ? "text-warn" : "text-muted"}`}>
                      {e?.note} {see(e)}
                    </p>
                  </div>
                  {able && (
                    <div className="space-y-1">
                      {input(s)}
                      <label className="flex items-center gap-1.5 text-xs">
                        <input
                          type="checkbox"
                          className="accent-brand"
                          checked={asked.includes(s.name)}
                          onChange={(ev) => setPicked({ ...picked, [s.name]: ev.target.checked })}
                        />
                        Pedir al bróker
                      </label>
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
        )}
        {able && specs.length > 0 && (
          <>
            <label className="block">
              <span className="text-muted">Mensaje para el bróker (opcional)</span>
              <textarea
                rows={2}
                value={message}
                onChange={(e) => setMessage(e.target.value)}
                className={`mt-1 ${FIELD}`}
              />
            </label>
            <div className="flex flex-wrap gap-2">
              <Button
                variant={typed.length ? "primary" : "plain"}
                disabled={busy || typed.length === 0}
                onClick={() => correct(Object.fromEntries(typed))}
              >
                Guardar y recalcular
              </Button>
              <Button
                variant={typed.length ? "plain" : "primary"}
                disabled={busy || (asked.length === 0 && !message.trim())}
                onClick={send}
              >
                {waiting ? "Volver a pedir" : "Pedir"}
                {asked.length > 0 && ` ${num(asked.length)} ${asked.length === 1 ? "dato" : "datos"}`}
              </Button>
            </div>
          </>
        )}
      </div>
    </Panel>
  );
}

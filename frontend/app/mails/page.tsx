"use client";

import { useState } from "react";
import { Badge, Button, Empty, ErrorNote, PageTitle, Panel, StatusBadge, Tabs } from "@/components/ui";
import { KIND, num, when } from "@/lib/format";
import { isReadOnly, useAction, useApi, useSession } from "@/lib/session";
import type { Kind } from "@/lib/types";

interface Candidate {
  id: string;
  kind: Kind;
  title: string;
  status: string;
  broker_reference: string | null;
  awaiting: string[];
  open: boolean;
}

interface Mail {
  id: string;
  broker_id: string;
  kind: Kind | null;
  status: "UNASSIGNED" | "ASSIGNED" | "DISCARDED";
  reason: string;
  attachments: number;
  received_at: string;
  case_id: string | null;
  resolved_by: string | null;
  resolved_at: string | null;
  note: string;
  candidates: Candidate[];
  hidden_candidates: number;
}

interface MailDetail extends Mail {
  /** Nulo cuando el contenido ya está en su expediente. */
  text: string | null;
  files: { filename: string; pages: number }[];
}

type Filter = "pending" | "resolved";
const FIELD = "rounded-md border border-line bg-surface px-2 py-1.5";

export default function Page() {
  const [filter, setFilter] = useState<Filter>("pending");
  const [picked, setPicked] = useState<string | null>(null);
  const { data, error, reload } = useApi<Mail[]>(`/mails?status=${filter}`, 4000);
  const current = data?.find((m) => m.id === picked) ?? data?.[0];

  return (
    <div className="space-y-4">
      <PageTitle title="Correos sin asignar" />
      <p className="max-w-3xl text-sm text-muted">
        Correos de brókeres sin la referencia del expediente, o que dejan dudas. Elige a cuál pertenece cada uno, abre un
        expediente nuevo o descártalo.
      </p>
      {error && <ErrorNote>{error}</ErrorNote>}
      <Tabs
        value={filter}
        onChange={(f) => {
          setFilter(f);
          setPicked(null);
        }}
        options={[
          { id: "pending", label: "Sin asignar", count: filter === "pending" ? data?.length : undefined },
          { id: "resolved", label: "Resueltos" },
        ]}
      />
      <div className="grid gap-4 xl:grid-cols-[18rem_minmax(0,1fr)]">
        <Panel className="self-start">
          {data?.length === 0 && (
            <Empty>{filter === "pending" ? "No hay correos sin asignar." : "Todavía no se ha resuelto ninguno."}</Empty>
          )}
          <ul className="max-h-[70vh] divide-y divide-line overflow-y-auto">
            {data?.map((m) => (
              <li key={m.id}>
                <button
                  type="button"
                  aria-pressed={current?.id === m.id}
                  onClick={() => setPicked(m.id)}
                  className={`w-full space-y-1 px-4 py-2.5 text-left text-sm ${
                    current?.id === m.id ? "bg-brand-soft" : "hover:bg-canvas"
                  }`}
                >
                  <span className="block font-medium">{m.reason}</span>
                  <span className="block text-xs text-muted">
                    {m.id} · {m.broker_id} · {when(m.received_at)}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </Panel>
        {current && <Detail key={current.id} id={current.id} onDone={reload} />}
      </div>
    </div>
  );
}

function Detail({ id, onDone }: { id: string; onDone: () => void }) {
  const { user, users, call, token } = useSession();
  const { busy, run } = useAction();
  const { data: m, error, reload } = useApi<MailDetail>(`/mails/${id}`, 5000);
  const [other, setOther] = useState("");
  const [kind, setKind] = useState("");
  const [reason, setReason] = useState("");
  if (error) return <ErrorNote>{error}</ErrorNote>;
  if (!m) return <Empty>Cargando…</Empty>;

  const act = (action: string, body: object, done: string) =>
    run(async () => {
      await call(`/mails/${id}/${action}`, "POST", body);
      onDone();
      reload();
      return done;
    });
  const assign = (caseId: string) =>
    act("assign", { case_id: caseId }, `Correo unido a ${caseId.toUpperCase()}. Una persona confirma los datos antes de decidir.`);
  const view = (n: number) =>
    run(async () => {
      const r = await fetch(`/api/mails/${id}/files/${n}.pdf`, { headers: { authorization: `Bearer ${token}` } });
      if (!r.ok) throw new Error("No se pudo abrir el adjunto");
      const url = URL.createObjectURL(await r.blob());
      window.open(url, "_blank");
      setTimeout(() => URL.revokeObjectURL(url), 60000);
    });
  const who = users.find((u) => u.username === m.resolved_by)?.name ?? m.resolved_by;
  const chosen = kind || m.kind || user.kinds.find((k) => k !== "PAYOUT") || "";

  return (
    <section aria-label={`Correo ${id}`} className="min-w-0 space-y-4">
      <Panel title={m.id} aside={<span className="text-sm text-muted">{m.broker_id} · {when(m.received_at)}</span>}>
        <div className="space-y-3 px-4 py-3 text-sm">
          <p className="rounded-md bg-warn-soft px-3 py-2 text-warn">{m.reason}</p>
          {m.status !== "UNASSIGNED" && (
            <p>
              {m.status === "ASSIGNED" ? `Unido a ${m.case_id}` : `Descartado: ${m.note}`} · {who}, {when(m.resolved_at)}
            </p>
          )}
          {m.text === null ? (
            <p className="text-muted">El contenido está en el expediente {m.case_id}.</p>
          ) : (
            <p className="rounded-md border border-line bg-canvas px-3 py-2 break-words whitespace-pre-line">
              {m.text || "El correo no lleva texto."}
            </p>
          )}
          {m.files.map((f, n) => (
            <Button key={n} variant="quiet" disabled={busy} onClick={() => view(n)}>
              Ver {f.filename} ({num(f.pages)} {f.pages === 1 ? "página" : "páginas"})
            </Button>
          ))}
        </div>
      </Panel>

      <Panel title="Expedientes posibles">
        {m.candidates.length === 0 && m.hidden_candidates === 0 && <Empty>Ninguno abierto coincide.</Empty>}
        <ul className="divide-y divide-line text-sm">
          {m.candidates.map((c) => (
            <li key={c.id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
              <div className="min-w-0 space-y-1">
                <p className="flex flex-wrap items-center gap-2 font-medium">
                  {c.title || c.id} <StatusBadge status={c.status} />
                </p>
                <p className="text-xs text-muted">
                  {c.id} · {KIND[c.kind]}
                  {c.broker_reference && ` · Ref. del bróker: ${c.broker_reference}`}
                </p>
                {c.awaiting.length > 0 && <Badge tone="info">Espera: {c.awaiting.join(", ")}</Badge>}
              </div>
              {m.status !== "ASSIGNED" && !isReadOnly(user) && (
                <Button variant="primary" disabled={busy || !c.open} onClick={() => assign(c.id)}>
                  {c.open ? "Unir a este" : "Cerrado"}
                </Button>
              )}
            </li>
          ))}
        </ul>
        {m.hidden_candidates > 0 && (
          <p className="border-t border-line px-4 py-2 text-xs text-muted">
            {m.hidden_candidates === 1
              ? "Hay 1 expediente más que tu rol no puede ver."
              : `Hay ${num(m.hidden_candidates)} expedientes más que tu rol no puede ver.`}
          </p>
        )}
      </Panel>

      {m.status !== "ASSIGNED" && !isReadOnly(user) && (
        <Panel title="Otra cosa">
          <div className="space-y-3 px-4 py-3 text-sm">
            <form
              className="flex flex-wrap items-center gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                assign(other.trim());
              }}
            >
              <label className="flex items-center gap-2">
                <span className="w-32 text-muted">Unir a otro</span>
                <input
                  value={other}
                  placeholder="SOL-2026-8800"
                  onChange={(e) => setOther(e.target.value)}
                  className={FIELD}
                />
              </label>
              <Button type="submit" disabled={busy || !other.trim()}>
                Unir
              </Button>
            </form>
            <div className="flex flex-wrap items-center gap-2">
              <label className="flex items-center gap-2">
                <span className="w-32 text-muted">Abrir uno nuevo</span>
                <select value={chosen} onChange={(e) => setKind(e.target.value)} className={FIELD}>
                  {user.kinds
                    .filter((k) => k !== "PAYOUT")
                    .map((k) => (
                      <option key={k} value={k}>
                        {KIND[k]}
                      </option>
                    ))}
                </select>
              </label>
              <Button disabled={busy} onClick={() => act("open", { kind: chosen }, "Expediente abierto con este correo")}>
                Abrir expediente
              </Button>
              {m.files.length > 0 && <span className="text-xs text-muted">Se lee el PDF, no el texto del correo.</span>}
            </div>
            {m.status === "UNASSIGNED" && (
              <form
                className="flex flex-wrap items-center gap-2"
                onSubmit={(e) => {
                  e.preventDefault();
                  act("discard", { reason: reason.trim() }, "Correo descartado. Sigue en «Resueltos» por si hay que recuperarlo.");
                }}
              >
                <label className="flex items-center gap-2">
                  <span className="w-32 text-muted">Descartar</span>
                  <input value={reason} placeholder="Motivo" onChange={(e) => setReason(e.target.value)} className={FIELD} />
                </label>
                <Button type="submit" disabled={busy || !reason.trim()}>
                  Descartar
                </Button>
              </form>
            )}
          </div>
        </Panel>
      )}
    </section>
  );
}

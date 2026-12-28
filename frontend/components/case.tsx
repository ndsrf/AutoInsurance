"use client";

import { useEffect, useState, type ReactNode } from "react";
import { CHANNEL, EVENT, FORMAT, KIND, ROUTE, eur, pct, show, temporalUrl, timeLeft, when, parseEur } from "@/lib/format";
import { useAction, useSession } from "@/lib/session";
import type { CaseDetail, Evidence, FieldSpec } from "@/lib/types";
import { Badge, Button, Panel, StatusBadge } from "./ui";

export interface Focus {
  page: number;
  quote: string | null;
}

const REVIEWERS: Record<string, string> = {
  UNDERWRITING: "underwriter",
  CLAIMS: "claims_handler",
  FINANCE: "finance",
};

export function CaseHeader({ c }: { c: CaseDetail }) {
  return (
    <div className="px-4 py-3">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-lg font-semibold">{c.title || c.id}</h2>
        <StatusBadge status={c.status} />
        {c.route && <Badge>{ROUTE[c.route]}</Badge>}
        {c.qa_sampled && <Badge tone="info">Muestra QA</Badge>}
      </div>
      <p className="mt-1 text-sm text-muted">
        {c.id} · {KIND[c.kind]} · {CHANNEL[c.channel]} · {c.broker_id} · {when(c.created_at)}
        {c.sla_due_at && ` · SLA: ${timeLeft(c.sla_due_at)}`}
      </p>
      {!c.seeded && (
        <a
          className="text-sm font-medium text-brand underline"
          href={temporalUrl(c.namespace, c.id)}
          target="_blank"
          rel="noreferrer"
        >
          Ver el historial en Temporal
        </a>
      )}
    </div>
  );
}

/** Página del PDF con la cita del agente resaltada. */
export function DocumentViewer({ c, focus, onPage }: { c: CaseDetail; focus: Focus; onPage: (n: number) => void }) {
  const { user } = useSession();
  const [failed, setFailed] = useState(false);
  const query = new URLSearchParams({ u: user.username, ...(focus.quote ? { quote: focus.quote } : {}) });
  const src = `/api/cases/${c.id}/pages/${focus.page}.png?${query}`;
  useEffect(() => setFailed(false), [src]);

  if (!c.document)
    return (
      <Panel title="Documento">
        <p className="p-4 text-sm text-muted">
          {c.seeded ? "Expediente histórico de muestra, sin documento." : "Entrada estructurada por API: no hay PDF ni extracción con IA."}
        </p>
      </Panel>
    );
  return (
    <Panel
      title={c.document.filename}
      aside={
        <div className="flex items-center gap-2 text-sm">
          <Button aria-label="Página anterior" disabled={focus.page <= 1} onClick={() => onPage(focus.page - 1)}>
            ‹
          </Button>
          Página {focus.page} de {c.document.pages}
          <Button
            aria-label="Página siguiente"
            disabled={focus.page >= c.document.pages}
            onClick={() => onPage(focus.page + 1)}
          >
            ›
          </Button>
        </div>
      }
    >
      {failed ? (
        <p role="alert" className="p-4 text-sm text-bad">
          Documento ilegible: la clave del cliente se destruyó o el servicio no responde.
        </p>
      ) : (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={src} alt={`Página ${focus.page} de ${c.document.filename}`} className="w-full" onError={() => setFailed(true)} />
      )}
      <p className="border-t border-line px-4 py-2 text-xs break-all text-muted">
        SHA-256 verificado: {c.document.sha256}
      </p>
    </Panel>
  );
}

export function Confidence({ e }: { e: Evidence }) {
  if (e.value == null) return <Badge tone="bad">Falta</Badge>;
  return <Badge tone={e.confidence >= 0.9 ? "ok" : e.confidence > 0 ? "warn" : "bad"}>{pct(e.confidence)}</Badge>;
}

export const display = (spec: FieldSpec, e: Evidence | undefined) =>
  e?.value == null ? "–" : spec.type === "money" ? eur(Number(e.value)) : spec.type === "int" ? String(e.value) : show(e.value);

export function Fields({
  c,
  focus,
  onFocus,
  reload,
}: {
  c: CaseDetail;
  focus: Focus;
  onFocus: (f: Focus) => void;
  reload: () => void;
}) {
  const { user, call } = useSession();
  const { busy, run } = useAction();
  const [edits, setEdits] = useState<Record<string, string> | null>(null);
  const ex = c.data.extraction;
  if (!ex || c.field_specs.length === 0) return null;
  const canEdit = c.queue != null && user.roles.includes(REVIEWERS[c.queue]);
  const hidden = Object.values(ex.redacted).reduce((a, b) => a + b, 0);

  const save = () =>
    run(async () => {
      const fields = Object.fromEntries(Object.entries(edits ?? {}).filter(([, v]) => v.trim()));
      if (Object.keys(fields).length === 0) throw new Error("No has cambiado ningún dato");
      await call(`/cases/${c.id}/corrections`, "POST", { fields });
      setEdits(null);
      setTimeout(reload, 1200);
      return "Datos corregidos. Se recalculan el riesgo y la decisión.";
    });

  return (
    <Panel
      title={
        <span className="flex flex-wrap items-center gap-2">
          Datos extraídos
          {ex.reading && <Badge tone={FORMAT[ex.reading.format][1]}>{FORMAT[ex.reading.format][0]}</Badge>}
        </span>
      }
      aside={
        canEdit &&
        (edits ? (
          <div className="flex gap-2">
            <Button onClick={() => setEdits(null)}>Cancelar</Button>
            <Button variant="primary" disabled={busy} onClick={save}>
              Guardar y recalcular
            </Button>
          </div>
        ) : (
          <Button onClick={() => setEdits({})}>Corregir datos</Button>
        ))
      }
    >
      <ul className="divide-y divide-line text-sm">
        {c.field_specs.map((spec) => {
          const e = ex.fields[spec.name];
          if (!spec.critical && e?.value == null && !edits) return null;
          if (edits)
            return (
              <li key={spec.name} className="px-4 py-2">
                <label className="grid gap-1 sm:grid-cols-[10rem_1fr] sm:items-center">
                  <span className="text-muted">{spec.label}</span>
                  <input
                    className="rounded-md border border-line px-2 py-1"
                    placeholder={display(spec, e)}
                    value={edits[spec.name] ?? ""}
                    onChange={(ev) => setEdits({ ...edits, [spec.name]: ev.target.value })}
                  />
                </label>
              </li>
            );
          const active = e?.page === focus.page && e?.quote === focus.quote;
          const body = (
            <>
              <span className="text-muted">{spec.label}</span>
              <span className="min-w-0 font-medium break-words">
                {display(spec, e)}
                {e?.note && <span className="block text-xs font-normal text-muted">{e.note}</span>}
              </span>
              <span className="flex items-center justify-end gap-2 text-xs text-muted">
                {e?.page && `Pág. ${e.page}`}
                {e && <Confidence e={e} />}
              </span>
            </>
          );
          const grid = "grid w-full grid-cols-[8.5rem_1fr_auto] items-baseline gap-2 px-4 py-2 text-left";
          return (
            <li key={spec.name}>
              {e?.page ? (
                <button
                  type="button"
                  aria-pressed={active}
                  className={`${grid} ${active ? "bg-mark/40" : "hover:bg-canvas"}`}
                  onClick={() => onFocus({ page: e.page ?? 1, quote: e.quote })}
                >
                  {body}
                </button>
              ) : (
                <div className={grid}>{body}</div>
              )}
            </li>
          );
        })}
      </ul>
      <p className="border-t border-line px-4 py-2 text-xs text-muted">
        {ex.summary}
        {ex.model && ` Modelo: ${ex.model}.`}
        {hidden > 0 && ` ${hidden} datos personales ocultados al agente.`}
      </p>
    </Panel>
  );
}

export function Reasons({ c }: { c: CaseDetail }) {
  const d = c.data.decision;
  if (!d) return null;
  const waiting = c.status === "PENDING_REVIEW";
  return (
    <Panel title={waiting ? "Por qué necesita una decisión" : "Motivos de la decisión"}>
      <ul className="space-y-1.5 px-4 py-3 text-sm">
        {d.reasons.map((r) => (
          <li key={r} className={waiting ? "rounded-md bg-warn-soft px-3 py-1.5 text-warn" : ""}>
            {r}
          </li>
        ))}
      </ul>
      {c.data.shadow && (
        <p className="border-t border-line px-4 py-2 text-xs text-muted">
          Shadow {c.data.shadow.version}: {ROUTE[c.data.shadow.route]} (
          {c.data.shadow.agrees ? "coincide" : "no coincide"} con la decisión real).
        </p>
      )}
    </Panel>
  );
}

export const Row = ({ label, children }: { label: string; children: ReactNode }) => (
  <div className="flex justify-between gap-4 px-4 py-1.5 text-sm">
    <dt className="text-muted">{label}</dt>
    <dd className="text-right font-medium">{children}</dd>
  </div>
);

/** Único punto de decisión humana. Los permisos los valida el workflow. */
export function DecisionForm({ c, reload }: { c: CaseDetail; reload: () => void }) {
  const { user, users, call, switchTo } = useSession();
  const { busy, run } = useAction();
  const [premium, setPremium] = useState("");
  const [text, setText] = useState("");
  useEffect(() => {
    setPremium("");
    setText("");
  }, [c.id]);
  if (c.status !== "PENDING_REVIEW" || !c.queue) return null;

  const role = REVIEWERS[c.queue];
  const review = c.data.review;
  const approvals = review?.approvals ?? [];
  const required = review?.required ?? 1;
  const signed = approvals.some((a) => a.sub === user.username);
  const able = user.roles.includes(role);
  const underwriting = c.kind === "PROPERTY" || c.kind === "LIFE";

  const send = (action: string) =>
    run(async () => {
      const adjusted = action === "APPROVE" && premium.trim() ? parseEur(premium) : null;
      if (Number.isNaN(adjusted)) throw new Error("El ajuste de prima no es un importe válido");
      const ack = await call<{ approvals: number; required: number }>(`/cases/${c.id}/decision`, "POST", {
        action,
        justification: text,
        adjusted_premium: adjusted,
      });
      setText("");
      setTimeout(reload, 500);
      if (action === "REQUEST_INFO") return "Petición enviada al bróker";
      if (action === "APPROVE" && ack.approvals < ack.required) return `Firma ${ack.approvals} de ${ack.required} registrada`;
      return "Decisión registrada";
    });

  return (
    <Panel title={required > 1 ? `Decisión con ${required} firmas distintas` : "Decisión"}>
      <div className="space-y-3 p-4 text-sm">
        {approvals.map((a) => (
          <p key={a.sub} className="rounded-md bg-ok-soft px-3 py-1.5 text-ok">
            Firmado por {a.name}, {when(a.at)}
          </p>
        ))}
        {review?.blocker && (
          <p className="rounded-md bg-bad-soft px-3 py-1.5 text-bad">No se puede aprobar: {review.blocker}</p>
        )}
        {!able || signed ? (
          <div>
            <p>{signed ? "Ya has firmado. Falta otra persona:" : `${user.name} no puede decidir aquí. Entra como:`}</p>
            <div className="mt-2 flex flex-wrap gap-2">
              {users
                .filter((u) => u.roles.includes(role) && !approvals.some((a) => a.sub === u.username))
                .map((u) => (
                  <Button key={u.username} onClick={() => switchTo(u.username)}>
                    {u.name}
                  </Button>
                ))}
            </div>
          </div>
        ) : (
          <>
            {underwriting && approvals.length === 0 && (
              <label className="block">
                <span className="text-muted">Ajuste de prima (opcional, EUR al año)</span>
                <input
                  inputMode="decimal"
                  value={premium}
                  onChange={(e) => setPremium(e.target.value)}
                  placeholder={String(c.data.rating?.premium ?? "")}
                  className="mt-1 w-full rounded-md border border-line px-2 py-1.5"
                />
              </label>
            )}
            <label className="block">
              <span className="text-muted">
                Justificación (obligatoria para rechazar{underwriting ? ", pedir información o ajustar la prima" : ""})
              </span>
              <textarea
                rows={2}
                value={text}
                onChange={(e) => setText(e.target.value)}
                className="mt-1 w-full rounded-md border border-line px-2 py-1.5"
              />
            </label>
            <div className="flex flex-wrap gap-2">
              <Button variant="primary" disabled={busy || !!review?.blocker} onClick={() => send("APPROVE")}>
                {c.kind === "PAYOUT" ? "Firmar pago" : c.kind === "PREMIUM" ? "Aceptar y actualizar PAS" : "Aprobar"}
              </Button>
              <Button variant="danger" disabled={busy} onClick={() => send("REJECT")}>
                Rechazar
              </Button>
              {c.kind !== "PAYOUT" && (
                <Button disabled={busy} onClick={() => send("REQUEST_INFO")}>
                  Pedir información
                </Button>
              )}
              {c.kind === "CLAIM" && (
                <Button disabled={busy} onClick={() => send("SEND_TO_SIU")}>
                  Derivar a SIU
                </Button>
              )}
            </div>
          </>
        )}
      </div>
    </Panel>
  );
}

export function Timeline({ c }: { c: CaseDetail }) {
  return (
    <Panel title="Trazabilidad">
      <ol className="space-y-2 px-4 py-3 text-sm">
        {c.audit.map((e) => (
          <li key={e.id} className="flex justify-between gap-3">
            <span>{EVENT[e.event] ?? e.event}</span>
            <span className="text-right text-xs text-muted">
              {e.actor}
              <br />
              {when(e.at)}
            </span>
          </li>
        ))}
      </ol>
      {c.archived_at && (
        <p className="border-t border-line px-4 py-2 text-xs text-muted">Archivado en WORM: {when(c.archived_at)}</p>
      )}
    </Panel>
  );
}

export function useFocus(c: CaseDetail | undefined): [Focus, (f: Focus) => void] {
  const [focus, setFocus] = useState<Focus & { id?: string }>({ page: 1, quote: null });
  // Al abrir un expediente se muestra el dato más dudoso.
  let current = focus;
  if (c?.data.extraction && focus.id !== c.id) {
    const cited = Object.values(c.data.extraction.fields).filter((f) => f.page && f.quote);
    const worst = cited.sort((a, b) => a.confidence - b.confidence)[0];
    current =
      worst && worst.confidence < 0.9
        ? { id: c.id, page: worst.page ?? 1, quote: worst.quote }
        : { id: c.id, page: 1, quote: null };
  }
  return [current, (f) => setFocus({ ...f, id: c?.id })];
}

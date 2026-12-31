"use client";

import { useEffect, useState, type ReactNode } from "react";
import { CAUSE, type Cause } from "@/components/learning/model";
import { CHANNEL, DOCUMENT, FORMAT, KIND, RIGHT_TYPE, ROUTE, STEP, day, eur, isLine, pct, show, temporalUrl, timeLeft, when, parseEur } from "@/lib/format";
import { useAction, useSession } from "@/lib/session";
import type { CaseDetail, Enclosure, Evidence, FieldSpec, Sorting, StepUse, User } from "@/lib/types";
import { useSharedQueue } from "./team";
import { Badge, Button, Panel, StatusBadge } from "./ui";

export interface Focus {
  page: number;
  quote: string | null;
  /** 0 o sin valor, la solicitud; n, el documento n de los que se le han unido. */
  source?: number;
}

const REVIEWERS: Record<string, string> = {
  UNDERWRITING: "underwriter",
  CLAIMS: "claims_handler",
  FINANCE: "finance",
};

/** Cola a la que pertenece, también mientras espera al bróker y ha salido de ella. */
const queueOf = (c: CaseDetail) => c.queue ?? (c.status === "WAITING_BROKER" ? (c.data.review?.queue ?? null) : null);
/** El turno es de su Responsable. Los expedientes que no se reparten los atiende cualquiera del rol. */
const canReview = (c: CaseDetail, user: User) => {
  const queue = queueOf(c);
  if (queue == null || !user.roles.includes(REVIEWERS[queue])) return false;
  const assignee = c.data.review?.assignee;
  return assignee === undefined || assignee?.sub === user.username;
};

/** Además del turno, un límite 0 en siniestros, pagos o primas no deja tocar nada. */
export function useCanReview(c: CaseDetail) {
  const { user } = useSession();
  return useSharedQueue(c)?.limit !== 0 && canReview(c, user);
}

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
        {c.id} · {KIND[c.kind]} · {CHANNEL[c.channel]} · {c.broker_id}
        {/* En suscripción sale junto a la tarifa. */}
        {c.rules_version && ["ENDORSEMENT", "CLAIM", "PAYOUT", "PREMIUM", "RENEWAL"].includes(c.kind) && ` · Reglas ${c.rules_version}`}
        {c.broker_reference && ` (su ref. ${c.broker_reference})`} · {when(c.created_at)}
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
      {c.archived_at && <p className="mt-1 text-xs text-muted">Archivado en WORM: {when(c.archived_at)}</p>}
    </div>
  );
}

/** «Factura», «Respuesta 2»: de dónde sale un dato. */
export function sourceName(c: CaseDetail, source: number): string {
  const found = c.data.replies ?? [];
  const mine = found[source - 1];
  if (!mine) return "Solicitud";
  if (mine.attachment) return mine.document.type === "APPLICATION" ? "Otra solicitud" : DOCUMENT[mine.document.type ?? "OTHER"];
  return `Respuesta ${source - found.filter((r) => r.attachment).length}`;
}

/** Qué ha dado de sí cada documento del envío. */
function Enclosures({ c, source, onFocus }: { c: CaseDetail; source: number; onFocus: (f: Focus) => void }) {
  const found = c.data.replies ?? [];
  if (!c.document || !found.some((r) => r.attachment)) return null;
  const labels = Object.fromEntries(c.field_specs.map((s) => [s.name, s.label]));
  const result = (r: Enclosure) => {
    if (r.problem) return `Sin leer: ${r.problem}`;
    if (r.fields?.length) return `Aporta: ${r.fields.map((f) => labels[f]).join(", ")}`;
    return r.document.type === "NO_DATA" ? "Se guarda, pero no se lee" : "No aporta datos nuevos";
  };
  const rows = [
    { document: c.document, text: "Abre el expediente" },
    ...found.map((r) => ({ document: r.document, text: result(r) })),
  ];
  return (
    <ul aria-label="Documentos del expediente" className="divide-y divide-line border-t border-line text-sm">
      {rows.map(({ document, text }, i) => (
        <li key={i}>
          <button
            type="button"
            aria-pressed={i === source}
            onClick={() => onFocus({ page: 1, quote: null, source: i })}
            className={`flex w-full flex-wrap items-baseline justify-between gap-x-3 px-4 py-2 text-left ${
              i === source ? "bg-brand-soft" : "hover:bg-canvas"
            }`}
          >
            <span className="min-w-0 break-all">
              <span className="font-medium">{sourceName(c, i)}</span> <span className="text-muted">{document.filename}</span>
            </span>
            <span className="text-xs text-muted">{text}</span>
          </button>
        </li>
      ))}
    </ul>
  );
}

const SORTED_BY = { CODE: "Clasificado por el código", AI: "Clasificado por la IA", RESERVE: "Clasificado por sus palabras, sin IA", NOBODY: "Sin clasificar" };

/** Quién dijo qué es un documento y, si se duda, por qué. */
export function SortedBy({ s }: { s: Sorting }) {
  const seemed = s.proposed_kind ? RIGHT_TYPE[s.proposed_kind] : s.proposed && DOCUMENT[s.proposed];
  return (
    <p className="text-xs text-muted">
      {SORTED_BY[s.by]}
      {s.step && ` (versión ${s.step.version}${s.confidence === null ? "" : `, confianza ${pct(s.confidence)}`})`}
      {s.why && `: ${s.why.replace(/\.$/, "")}`}.
      {s.doubt && (
        <span className="text-warn">
          {" "}
          {s.doubt}.{seemed && s.proposed !== "OTHER" && ` Parecía: ${seemed}.`}
        </span>
      )}
    </p>
  );
}

/** Página del PDF con la cita del agente resaltada. */
export function DocumentViewer({ c, focus, onFocus }: { c: CaseDetail; focus: Focus; onFocus: (f: Focus) => void }) {
  const { user } = useSession();
  const [failed, setFailed] = useState(false);
  const documents = [c.document, ...(c.data.replies ?? []).map((r) => r.document)];
  const source = documents[focus.source ?? 0] ? (focus.source ?? 0) : documents.findIndex(Boolean);
  const shown = documents[source];
  const turn = (page: number) => onFocus({ page, quote: null, source });
  const query = new URLSearchParams({
    u: user.username,
    source: String(source),
    ...(focus.quote ? { quote: focus.quote } : {}),
  });
  const src = `/api/cases/${c.id}/pages/${focus.page}.png?${query}`;
  useEffect(() => setFailed(false), [src]);

  if (!shown)
    return (
      <Panel title="Documento">
        <p className="p-4 text-sm text-muted">
          {c.seeded ? "Expediente histórico de muestra, sin documento." : c.kind === "RENEWAL" ? "Los datos salen de la póliza." : "Entrada estructurada por API: no hay PDF ni extracción con IA."}
        </p>
      </Panel>
    );
  return (
    <Panel
      title={
        documents.filter(Boolean).length > 1 ? (
          <select
            aria-label="Documento"
            value={source}
            onChange={(e) => onFocus({ page: 1, quote: null, source: Number(e.target.value) })}
            className="max-w-full rounded-md border border-line bg-surface px-2 py-1 text-sm"
          >
            {documents.map(
              (d, i) =>
                d && (
                  <option key={i} value={i}>
                    {sourceName(c, i)}: {d.filename}
                  </option>
                ),
            )}
          </select>
        ) : (
          shown.filename
        )
      }
      aside={
        <div className="flex items-center gap-2 text-sm">
          <Button aria-label="Página anterior" disabled={focus.page <= 1} onClick={() => turn(focus.page - 1)}>
            ‹
          </Button>
          Página {focus.page} de {shown.pages}
          <Button
            aria-label="Página siguiente"
            disabled={focus.page >= shown.pages}
            onClick={() => turn(focus.page + 1)}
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
        <img src={src} alt={`Página ${focus.page} de ${shown.filename}`} className="w-full" onError={() => setFailed(true)} />
      )}
      <Enclosures c={c} source={source} onFocus={onFocus} />
      {shown.sorting && (
        <div className="border-t border-line px-4 py-2">
          <SortedBy s={shown.sorting} />
        </div>
      )}
      <p className="border-t border-line px-4 py-2 text-xs break-all text-muted">
        SHA-256 verificado: {shown.sha256}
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
  const { call } = useSession();
  const { busy, run } = useAction();
  const canEdit = useCanReview(c);
  const [edits, setEdits] = useState<Record<string, string> | null>(null);
  const [cause, setCause] = useState<Cause | null>(null);
  const ex = c.data.extraction;
  if (!ex || c.field_specs.length === 0) return null;
  const hidden = Object.values(ex.redacted).reduce((a, b) => a + b, 0);

  // Un formato conocido lo lee el código: ahí no hay nada que aprender.
  const readByAI = ex.reading?.format !== "STANDARD";

  const save = () =>
    run(async () => {
      const fields = Object.fromEntries(Object.entries(edits ?? {}).filter(([, v]) => v.trim()));
      if (Object.keys(fields).length === 0) throw new Error("No has cambiado ningún dato");
      await call(`/cases/${c.id}/corrections`, "POST", { fields, ...(cause && { cause }) });
      setEdits(null);
      setCause(null);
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
            <Button
              onClick={() => {
                setEdits(null);
                setCause(null);
              }}
            >
              Cancelar
            </Button>
            <Button variant="primary" disabled={busy} onClick={save}>
              Guardar y recalcular
            </Button>
          </div>
        ) : (
          <Button onClick={() => setEdits({})}>Corregir datos</Button>
        ))
      }
    >
      {edits && readByAI && (
        <div role="group" aria-label="Por qué lo corriges" className="space-y-1.5 border-b border-line px-4 py-2 text-sm">
          <p className="text-muted">Por qué lo corriges (opcional). Solo sirve para aprender lo que la IA leyó mal.</p>
          <div className="flex flex-wrap gap-2">
            {(Object.keys(CAUSE) as Cause[]).map((id) => (
              <button
                key={id}
                type="button"
                aria-pressed={cause === id}
                onClick={() => setCause(cause === id ? null : id)}
                className={`rounded-md border px-2 py-1 text-xs font-semibold ${
                  cause === id ? "border-brand bg-brand-soft text-brand" : "border-line hover:bg-canvas"
                }`}
              >
                {CAUSE[id]}
              </button>
            ))}
          </div>
        </div>
      )}
      <ul className="divide-y divide-line text-sm">
        {c.field_specs.map((spec) => {
          const e = ex.fields[spec.name];
          if (!spec.critical && e?.value == null && !edits) return null;
          if (edits)
            return (
              <li key={spec.name} className="px-4 py-2">
                <label className="grid gap-1 sm:grid-cols-[10rem_1fr] sm:items-center">
                  <span className="text-muted">{spec.label}</span>
                  {spec.options?.length ? (
                    <select
                      className="min-w-0 rounded-md border border-line bg-surface px-2 py-1"
                      value={edits[spec.name] ?? ""}
                      onChange={(ev) => setEdits({ ...edits, [spec.name]: ev.target.value })}
                    >
                      <option value="">{e?.value == null ? "Sin contestar" : `Sin cambios (${display(spec, e)})`}</option>
                      {spec.options.map((o) => (
                        <option key={o}>{o}</option>
                      ))}
                    </select>
                  ) : (
                    <input
                      className="min-w-0 rounded-md border border-line px-2 py-1"
                      placeholder={display(spec, e)}
                      value={edits[spec.name] ?? ""}
                      onChange={(ev) => setEdits({ ...edits, [spec.name]: ev.target.value })}
                    />
                  )}
                </label>
              </li>
            );
          const active =
            e?.page === focus.page && e?.quote === focus.quote && (e?.source ?? 0) === (focus.source ?? 0);
          const body = (
            <>
              <span className="text-muted">{spec.label}</span>
              <span className="min-w-0 font-medium break-words">
                {display(spec, e)}
                {!!e?.source && <span className="block text-xs font-normal text-muted">{sourceName(c, e.source)}</span>}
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
                  onClick={() => onFocus({ page: e.page ?? 1, quote: e.quote, source: e.source })}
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
        {readBy(ex)}
        {hidden > 0 && ` ${hidden} datos personales ocultados al agente.`}
      </p>
    </Panel>
  );
}

/** Los que no son de un ramo. */
const STEP_OF: Record<string, string> = { "ingestion-agent": "ingestion", "verification-agent": "verification" };

/** Con qué versión de IA se hizo cada paso. Los Expedientes antiguos solo tienen uno. */
export function readBy(ex: { model: string; steps?: StepUse[] }): string {
  if (!ex.steps?.length) return ex.model ? ` Modelo: ${ex.model}.` : "";
  return ex.steps
    .map((s) => ` ${STEP[STEP_OF[s.agent_id] ?? "interpretation"]}: ${s.version}, ${s.model}.`)
    .join("");
}

export function Reasons({ c }: { c: CaseDetail }) {
  const d = c.data.decision;
  if (!d) return null;
  const waiting = c.status === "PENDING_REVIEW" || c.status === "WAITING_BROKER";
  return (
    <Panel title={waiting ? "Por qué necesita una decisión" : "Motivos de la decisión"}>
      <ul className="space-y-1.5 px-4 py-3 text-sm">
        {d.reasons.map((r) => (
          <li key={r} className={waiting ? "rounded-md bg-warn-soft px-3 py-1.5 text-warn" : ""}>
            {r}
          </li>
        ))}
      </ul>
      {c.data.automatic && c.status !== "PENDING_REVIEW" && (
        <div className="border-t border-line px-4 py-2 text-xs text-muted">
          <p>Lo han decidido las reglas, sin intervención de nadie:</p>
          <ul>
            {c.data.automatic.rules.map((r) => (
              <li key={r.rules}>
                {r.rules} {r.version}, responsable: {r.responsible?.name ?? "sin nombrar"}
              </li>
            ))}
          </ul>
        </div>
      )}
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
  const { user, active, call, switchTo } = useSession();
  const { busy, run } = useAction();
  const [premium, setPremium] = useState("");
  const [text, setText] = useState("");
  useEffect(() => {
    setPremium("");
    setText("");
  }, [c.id]);
  const able = useCanReview(c);
  const shared = useSharedQueue(c);
  const queue = queueOf(c);
  if (!queue || (c.status !== "PENDING_REVIEW" && c.status !== "WAITING_BROKER")) return null;

  const role = REVIEWERS[queue];
  const review = c.data.review;
  const approvals = review?.approvals ?? [];
  const required = review?.required ?? 1;
  const signed = approvals.some((a) => a.sub === user.username);
  const short = shared?.limit !== undefined && shared.limit < shared.amount;
  const assignee = review?.assignee;
  const next = active.filter((u) =>
    assignee === undefined
      ? shared
        ? shared.able.some((m) => m.username === u.username)
        : u.roles.includes(role) && !approvals.some((a) => a.sub === u.username)
      : u.username === assignee?.sub,
  );
  const renewal = c.kind === "RENEWAL";
  const underwriting = isLine(c.kind) || renewal;
  // Con datos que faltan, la petición se prepara en su propio panel.
  const gaps = review?.gaps && review.gaps.ask.length + review.gaps.look.length > 0;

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
        {shared && shared.able.length + approvals.length < required && (
          <p className="rounded-md bg-warn-soft px-3 py-1.5 text-warn">
            No hay bastantes personas con límite para {eur(shared.amount)}. Gobierno IA tiene que ampliar alguno.
          </p>
        )}
        {!able || signed ? (
          <div>
            <p>
              {signed ? "Ya has firmado. Falta otra persona" : `${user.name} no puede decidir aquí`}
              {assignee === null ? ". Un sénior tiene que asignarlo." : signed ? ":" : ". Entra como:"}
            </p>
            <div className="mt-2 flex flex-wrap gap-2">
              {next.map((u) => (
                <Button key={u.username} onClick={() => switchTo(u.username)}>
                  {u.name}
                </Button>
              ))}
            </div>
          </div>
        ) : (
          <>
            {short && (
              <div className="rounded-md bg-warn-soft px-3 py-1.5 text-warn">
                <p>
                  Puedes aprobar hasta {eur(shared.limit)} y hace falta cubrir {eur(shared.amount)}.
                  {next.length > 0 && " Puede aprobarlo:"}
                </p>
                <div className="mt-1.5 flex flex-wrap gap-2">
                  {next.map((u) => (
                    <Button key={u.username} onClick={() => switchTo(u.username)}>
                      {u.name}
                    </Button>
                  ))}
                </div>
              </div>
            )}
            {review?.proposal && (
              <div className="rounded-md bg-brand-soft px-3 py-2">
                <p>
                  Al aprobar sale una oferta al bróker, válida {review.proposal.valid_days} días. {renewal ? "La póliza se renueva" : "La póliza se emite"} solo si la acepta.
                </p>
                {review.proposal.billing && review.proposal.effective_from && review.proposal.effective_to && (
                  <p className="mt-1">
                    Cubre del {day(review.proposal.effective_from)} al {day(review.proposal.effective_to)}. En total son{" "}
                    {eur(review.proposal.billing.total)} con impuestos y recargos, en{" "}
                    {review.proposal.billing.receipts.length === 1 ? "un recibo" : `${review.proposal.billing.receipts.length} recibos`}.
                  </p>
                )}
                {!!review.proposal.coverages?.length && <p className="mt-1">Coberturas: {review.proposal.coverages.join(", ")}.</p>}
                {review.proposal.options.length > 0 && (
                  <p className="mt-1">
                    Podrá cambiar la franquicia de {eur(review.proposal.deductible)} por{" "}
                    {review.proposal.options.map((q) => `${eur(q.deductible)} (${eur(q.premium)} al año)`).join(" o ")}. Si ajustas la prima,
                    cambian en proporción.
                  </p>
                )}
              </div>
            )}
            {underwriting && approvals.length === 0 && (
              <label className="block">
                <span className="text-muted">Ajuste de prima (opcional, EUR al año)</span>
                <input
                  inputMode="decimal"
                  value={premium}
                  onChange={(e) => setPremium(e.target.value)}
                  placeholder={String((renewal ? c.data.renewal?.premium : c.data.rating?.premium) ?? "")}
                  className="mt-1 w-full rounded-md border border-line px-2 py-1.5"
                />
              </label>
            )}
            <label className="block">
              <span className="text-muted">
                Justificación (obligatoria para {renewal ? "no renovar o ir contra la propuesta" : "rechazar"}{underwriting ? `${gaps ? "" : ", pedir información"} o ajustar la prima` : ""})
              </span>
              <textarea
                rows={2}
                value={text}
                onChange={(e) => setText(e.target.value)}
                className="mt-1 w-full rounded-md border border-line px-2 py-1.5"
              />
            </label>
            <div className="flex flex-wrap gap-2">
              <Button variant="primary" disabled={busy || short || !!review?.blocker} onClick={() => send("APPROVE")}>
                {c.kind === "PAYOUT" ? "Firmar pago" : c.kind === "PREMIUM" ? "Aceptar y actualizar PAS" : renewal ? "Ofrecer la renovación" : "Aprobar"}
              </Button>
              <Button variant="danger" disabled={busy} onClick={() => send("REJECT")}>
                {renewal ? "No renovar" : "Rechazar"}
              </Button>
              {c.kind !== "PAYOUT" && !gaps && (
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

export function useFocus(c: CaseDetail | undefined): [Focus, (f: Focus) => void] {
  const [focus, setFocus] = useState<Focus & { id?: string }>({ page: 1, quote: null });
  // Al abrir un expediente se muestra el dato más dudoso o, si no hay, lo último que ha dicho el bróker.
  let current = focus;
  if (c?.data.extraction && focus.id !== c.id) {
    const cited = Object.values(c.data.extraction.fields).filter((f) => f.page && f.quote);
    const worst = cited.sort((a, b) => a.confidence - b.confidence)[0];
    const replied = cited.sort((a, b) => (b.source ?? 0) - (a.source ?? 0))[0];
    const first = worst && worst.confidence < 0.9 ? worst : replied?.source ? replied : null;
    current =
      first
        ? { id: c.id, page: first.page ?? 1, quote: first.quote, source: first.source }
        : { id: c.id, page: 1, quote: null };
  }
  return [current, (f) => setFocus({ ...f, id: c?.id })];
}

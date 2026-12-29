"use client";

import { useEffect, useRef, useState } from "react";
import { CaseHeader, DocumentViewer, Fields, Reasons, useFocus } from "@/components/case";
import { GoldenCases, SaveGoldenCase } from "@/components/golden";
import { CaseHistory } from "@/components/history";
import { Badge, Button, Cell, Empty, ErrorNote, PageTitle, Panel, Stat, Table } from "@/components/ui";
import { CHANNEL, KIND, ROUTE, eur, num, pct, when } from "@/lib/format";
import { useAction, useApi, useSession } from "@/lib/session";
import type { CaseDetail, CaseRow } from "@/lib/types";

interface Kpis {
  closed: number;
  automatic: number;
  stp_rate: number;
  reviewed: number;
  pending: number;
  override_rate: number;
  override_threshold: number;
  alert: boolean;
}

interface QaReview {
  verdict: "AGREE" | "DISAGREE";
  category: string | null;
  correct_route: string | null;
  comment: string;
  reviewer: string;
  at: string;
}

type Sample = CaseRow & { qa: QaReview | null };

interface Candidate {
  case_id: string;
  kind: string;
  automatic_route: string;
  correct_route: string;
  category: string;
  comment: string;
  added_by: string;
  at: string;
}

interface Switch {
  agent_id: string;
  label: string;
  engaged: boolean;
}

const AGENTS: Record<string, string> = {
  PROPERTY: "property-uw-agent",
  LIFE: "life-uw-agent",
  ENDORSEMENT: "endorsement-agent",
};
/** Uno para todos los Ramos configurables. */
const LINE_AGENT = "line-uw-agent";
const CATEGORY: Record<string, string> = {
  EXTRACCION: "Extracción",
  RATING: "Rating",
  APETITO: "Apetito",
  DOCUMENTACION: "Documentación",
};
const ROUTES = ["AUTO_APPROVE", "HUMAN_REVIEW", "AUTO_REJECT"];
const field = "mt-1 w-full rounded-md border border-line bg-surface px-2 py-1.5";

export default function Inspection() {
  const { user, users, lines } = useSession();
  const seesCases = user.kinds.length > 0;
  const [kind, setKind] = useState("");
  const [picked, setPicked] = useState<string | null>(null);
  const kpis = useApi<Kpis>(kind ? `/qa/kpis?kind=${kind}` : "/qa/kpis");
  const samples = useApi<Sample[]>(seesCases ? "/qa/samples" : null);
  const golden = useApi<Candidate[]>("/qa/golden-candidates", 5000);
  const rows = samples.data?.filter((c) => !kind || c.kind === kind);
  const candidates = golden.data?.filter((c) => !kind || c.kind === kind);
  const selected = rows?.find((c) => c.id === picked);
  const k = kpis.data;
  const name = (u: string) => users.find((x) => x.username === u)?.name ?? u;

  return (
    <div className="space-y-4">
      <PageTitle title="Inspección aleatoria">
        <label className="flex items-center gap-2 text-sm text-muted">
          Ramo
          <select
            value={kind}
            onChange={(e) => {
              setKind(e.target.value);
              setPicked(null);
            }}
            className="rounded-md border border-line bg-surface px-2 py-1.5 text-ink"
          >
            <option value="">Todos</option>
            {[...Object.keys(AGENTS), ...lines.map((l) => l.kind)].map((x) => (
              <option key={x} value={x}>
                {KIND[x]}
              </option>
            ))}
          </select>
        </label>
      </PageTitle>

      {kpis.error && <ErrorNote>{kpis.error}</ErrorNote>}
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Stat
          label="Tasa de automatización (STP)"
          value={k ? pct(k.stp_rate) : "…"}
          hint={k && `${num(k.automatic)} automáticos de ${num(k.closed)} cerrados en 30 días`}
        />
        <Stat label="Muestras revisadas" value={k ? num(k.reviewed) : "…"} hint={k && `${num(k.pending)} pendientes`} />
        <Stat
          label="Tasa de desacuerdo (override rate)"
          value={k ? pct(k.override_rate, 1) : "…"}
          tone={k?.alert ? "bad" : undefined}
          hint={k && `Umbral de alerta: ${pct(k.override_threshold)}`}
        />
        <KillSwitches kind={kind} />
      </div>
      {k?.alert && (
        <p role="alert" className="rounded-md bg-bad-soft px-4 py-2.5 text-sm font-semibold text-bad">
          Alerta: la tasa de desacuerdo ({pct(k.override_rate, 1)}) supera el umbral del {pct(k.override_threshold)}.
          Revisa los criterios del agente antes de seguir automatizando.
        </p>
      )}

      {seesCases && (
        <Panel title="Expedientes en la muestra">
          {samples.error && <ErrorNote>{samples.error}</ErrorNote>}
          {!rows && !samples.error && <Empty>Cargando…</Empty>}
          {rows?.length === 0 && <Empty>No hay expedientes en la muestra para este ramo.</Empty>}
          {!!rows?.length && (
            <div className="max-h-[60vh] overflow-y-auto">
              <Table
                head={["Expediente", "Decisión automática", "Canal y bróker", "Prima / suma", "Versión", "Revisión", "Acción"]}
              >
                {rows.map((c) => (
                  <tr key={c.id} className={c.id === picked ? "bg-brand-soft" : ""}>
                    <Cell>
                      <span className="font-semibold">{c.title || c.id}</span>
                      <span className="block text-xs whitespace-nowrap text-muted">
                        {c.id} · {KIND[c.kind]}
                      </span>
                    </Cell>
                    <Cell>{c.route ? (ROUTE[c.route] ?? c.route) : "–"}</Cell>
                    <Cell>
                      {CHANNEL[c.channel] ?? c.channel}
                      <span className="block text-xs text-muted">{c.broker_id}</span>
                    </Cell>
                    <Cell className="whitespace-nowrap">
                      {eur(c.premium)}
                      <span className="block text-xs text-muted">Suma: {eur(c.amount)}</span>
                    </Cell>
                    <Cell>
                      {c.config_version ?? "–"}
                      {c.workflow_version && (
                        <span className="block text-xs whitespace-nowrap text-muted">
                          Workflow {c.workflow_version}
                        </span>
                      )}
                    </Cell>
                    <Cell>
                      {!c.qa ? (
                        <Badge tone="warn">Pendiente</Badge>
                      ) : c.qa.verdict === "AGREE" ? (
                        <Badge tone="ok">Conforme</Badge>
                      ) : (
                        <Badge tone="bad">Discrepancia</Badge>
                      )}
                    </Cell>
                    <Cell>
                      <Button aria-label={`Inspeccionar ${c.id}`} onClick={() => setPicked(c.id)}>
                        Inspeccionar
                      </Button>
                    </Cell>
                  </tr>
                ))}
              </Table>
            </div>
          )}
        </Panel>
      )}

      {selected && (
        <Detail
          key={selected.id}
          sample={selected}
          reviewerName={name}
          onClose={() => setPicked(null)}
          onReviewed={() => {
            samples.reload();
            kpis.reload();
            golden.reload();
          }}
        />
      )}

      <Panel title="Candidatos al Golden Dataset">
        {golden.error && <ErrorNote>{golden.error}</ErrorNote>}
        {!candidates && !golden.error && <Empty>Cargando…</Empty>}
        {candidates?.length === 0 && <Empty>Todavía no hay discrepancias registradas.</Empty>}
        {!!candidates?.length && (
          <Table head={["Expediente", "Automática", "Correcta", "Categoría", "Comentario", "Añadido por"]}>
            {candidates.map((g) => (
              <tr key={g.case_id}>
                <Cell className="whitespace-nowrap">
                  {g.case_id}
                  <span className="block text-xs text-muted">{KIND[g.kind] ?? g.kind}</span>
                </Cell>
                <Cell>{ROUTE[g.automatic_route] ?? g.automatic_route}</Cell>
                <Cell>{ROUTE[g.correct_route] ?? g.correct_route}</Cell>
                <Cell>{CATEGORY[g.category] ?? g.category}</Cell>
                <Cell className="min-w-56">{g.comment}</Cell>
                <Cell className="whitespace-nowrap">
                  {name(g.added_by)}
                  <span className="block text-xs text-muted">{when(g.at)}</span>
                </Cell>
              </tr>
            ))}
          </Table>
        )}
      </Panel>
      <GoldenCases kind={kind} name={name} />
    </div>
  );
}

function KillSwitches({ kind }: { kind: string }) {
  const { user, call } = useSession();
  const { busy, run } = useAction();
  const { data, error, reload } = useApi<Switch[]>("/governance/kill-switches");
  const ids = kind ? [AGENTS[kind] ?? LINE_AGENT] : [...Object.values(AGENTS), LINE_AGENT];
  const shown = data?.filter((s) => ids.includes(s.agent_id));
  const governance = user.roles.includes("ai_governance");
  const senior = user.roles.includes("senior_underwriter");

  const set = (s: Switch, engaged: boolean) =>
    run(async () => {
      await call(`/governance/kill-switches/${s.agent_id}`, "PUT", { engaged });
      await reload();
      return engaged ? `Agente ${s.label} en pausa` : `Agente ${s.label} reactivado`;
    });

  return (
    <Stat
      label="Kill Switch"
      tone={shown?.some((s) => s.engaged) ? "bad" : undefined}
      hint={error}
      value={
        !shown ? (
          error ? "–" : "…"
        ) : (
          <span className="block space-y-1.5 text-sm">
            {shown.map((s) => (
              <span key={s.agent_id} className="flex flex-wrap items-center justify-between gap-2">
                <span>
                  {s.label}: <Badge tone={s.engaged ? "bad" : "ok"}>{s.engaged ? "En pausa" : "Activo"}</Badge>
                </span>
                {(governance || (senior && !s.engaged)) && (
                  <Button
                    variant={s.engaged ? "plain" : "danger"}
                    disabled={busy}
                    aria-label={`${s.engaged ? "Reactivar" : "Pausar"} ${s.label}`}
                    onClick={() => set(s, !s.engaged)}
                  >
                    {s.engaged ? "Reactivar" : "Pausar"}
                  </Button>
                )}
              </span>
            ))}
          </span>
        )
      }
    />
  );
}

function Detail({
  sample,
  reviewerName,
  onClose,
  onReviewed,
}: {
  sample: Sample;
  reviewerName: (u: string) => string;
  onClose: () => void;
  onReviewed: () => void;
}) {
  const { data: c, error, reload } = useApi<CaseDetail>(`/cases/${sample.id}`);
  const [focus, setFocus] = useFocus(c);
  const ref = useRef<HTMLElement>(null);
  const loaded = !!c;
  useEffect(() => {
    ref.current?.scrollIntoView({ block: "start" });
  }, [loaded]);
  const qa = sample.qa;

  return (
    <section ref={ref} aria-label={`Inspección de ${sample.id}`} className="scroll-mt-4 space-y-4">
      <div className="flex justify-end">
        <Button onClick={onClose}>Cerrar inspección</Button>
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
          <div className="grid gap-4 lg:grid-cols-2">
            <div className="min-w-0 space-y-4">
              <DocumentViewer c={c} focus={focus} onFocus={setFocus} />
            </div>
            <div className="min-w-0 space-y-4">
              <Reasons c={c} />
              {qa ? (
                <Panel title="Revisión de calidad">
                  <div className="space-y-2 px-4 py-3 text-sm">
                    <Badge tone={qa.verdict === "AGREE" ? "ok" : "bad"}>
                      {qa.verdict === "AGREE" ? "Conforme" : "Discrepancia"}
                    </Badge>
                    <p className="text-muted">
                      {reviewerName(qa.reviewer)}, {when(qa.at)}
                    </p>
                    {qa.verdict === "DISAGREE" && (
                      <p>
                        {qa.category && `${CATEGORY[qa.category] ?? qa.category}. `}
                        {qa.correct_route && `Decisión correcta: ${ROUTE[qa.correct_route]}.`}
                      </p>
                    )}
                    <p>{qa.comment || "Sin comentario."}</p>
                  </div>
                </Panel>
              ) : (
                <ReviewForm
                  sample={sample}
                  onDone={() => {
                    onReviewed();
                    reload();
                  }}
                />
              )}
              <Fields c={c} focus={focus} onFocus={setFocus} reload={reload} />
              <SaveGoldenCase c={c} />
              {!c.seeded && <CaseHistory id={c.id} policy={c.policy_id} />}
            </div>
          </div>
        </>
      )}
    </section>
  );
}

function ReviewForm({ sample, onDone }: { sample: Sample; onDone: () => void }) {
  const { user, call, switchTo } = useSession();
  const { busy, run } = useAction();
  const [verdict, setVerdict] = useState<"AGREE" | "DISAGREE">("AGREE");
  const [category, setCategory] = useState("");
  const [route, setRoute] = useState("");
  const [comment, setComment] = useState("");

  if (!user.roles.includes("senior_underwriter"))
    return (
      <Panel title="Revisión de calidad">
        <div className="space-y-2 p-4 text-sm">
          <p>Solo un suscriptor sénior puede registrar la revisión.</p>
          <Button disabled={busy} onClick={() => run(() => switchTo("carlos.qa"))}>
            Entrar como carlos.qa
          </Button>
        </div>
      </Panel>
    );

  const disagree = verdict === "DISAGREE";
  const complete = !disagree || (!!category && !!route && !!comment.trim());
  const send = () =>
    run(async () => {
      await call(`/qa/samples/${sample.id}/review`, "POST", {
        verdict,
        category: disagree ? category : null,
        correct_route: disagree ? route : null,
        comment,
      });
      onDone();
      return "Revisión registrada";
    });

  return (
    <Panel title="Revisión de calidad">
      <form
        className="space-y-3 p-4 text-sm"
        onSubmit={(e) => {
          e.preventDefault();
          send();
        }}
      >
        <fieldset className="flex flex-wrap gap-4">
          <legend className="mb-1 text-muted">Resultado</legend>
          {(["AGREE", "DISAGREE"] as const).map((v) => (
            <label key={v} className="flex items-center gap-1.5">
              <input type="radio" name="verdict" checked={verdict === v} onChange={() => setVerdict(v)} />
              {v === "AGREE" ? "Conforme" : "Discrepancia"}
            </label>
          ))}
        </fieldset>
        {disagree && (
          <>
            <label className="block">
              <span className="text-muted">Categoría</span>
              <select required value={category} onChange={(e) => setCategory(e.target.value)} className={field}>
                <option value="">Elige una categoría</option>
                {Object.entries(CATEGORY).map(([id, label]) => (
                  <option key={id} value={id}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
            <label className="block">
              <span className="text-muted">Decisión correcta</span>
              <select required value={route} onChange={(e) => setRoute(e.target.value)} className={field}>
                <option value="">Elige la decisión</option>
                {ROUTES.filter((r) => r !== sample.route).map((r) => (
                  <option key={r} value={r}>
                    {ROUTE[r]}
                  </option>
                ))}
              </select>
            </label>
          </>
        )}
        <label className="block">
          <span className="text-muted">Comentario {disagree ? "(obligatorio)" : "(opcional)"}</span>
          <textarea
            rows={3}
            required={disagree}
            value={comment}
            onChange={(e) => setComment(e.target.value)}
            className={field}
          />
        </label>
        <Button type="submit" variant="primary" disabled={busy || !complete}>
          Registrar revisión
        </Button>
      </form>
    </Panel>
  );
}

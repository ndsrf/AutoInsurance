"use client";

import Link from "next/link";
import { useState } from "react";
import { KIND, num, show, when } from "@/lib/format";
import { isReadOnly, useAction, useSession } from "@/lib/session";
import { INPUT, Labelled } from "../rules/inputs";
import { APPROVER_LABEL, describe, type Catalogue, type FullVersion } from "../rules/model";
import { Badge, Button, Panel } from "../ui";
import { CorrectionList, usePerson } from "./corrections";
import { ExamLine } from "./exam";
import { EFFECT, PART, STATUS, type Draft, type Group, type Rate } from "./model";

const STEPS = ["Recoger", "Proponer", "Examinar", "Aprobar", "Vigilar"];

function stepOf(g: Group): number {
  if (g.status === "COLLECTING") return 0;
  if (g.status === "READY" || g.status === "REVERTED") return 1;
  if (g.status === "PROPOSED") return g.draft?.exam?.passed && g.draft.passed ? 3 : 2;
  return 4;
}

export function GroupCard({
  group: g,
  catalogue,
  enoughAfter,
  reload,
}: {
  group: Group;
  catalogue?: Catalogue;
  enoughAfter: number;
  reload: () => Promise<void>;
}) {
  const { user, call } = useSession();
  const { busy, run } = useAction();
  const person = usePerson();
  const [dismissing, setDismissing] = useState(false);
  const [reason, setReason] = useState("");
  const [status, tone] = STATUS[g.status];
  const current = stepOf(g);
  const people = new Set(g.corrections.map((c) => c.by)).size;
  const canAct = !isReadOnly(user) && g.status !== "DISMISSED";
  const governs = user.roles.includes("ai_governance");
  const d = g.draft;
  const example = g.corrections.find((c) => c.teaches && c.case_id) ?? g.corrections.find((c) => c.teaches);
  // Una propuesta que no se ha aprobado se puede pedir otra vez.
  const open = !d || d.status === "draft";
  // Si se quitó el cambio, el fallo vuelve a estar sin arreglar.
  const unsolved = g.status === "READY" || g.status === "REVERTED";

  const act = (action: () => Promise<string>) =>
    run(async () => {
      try {
        return await action();
      } finally {
        await reload();
      }
    });

  const propose = (place?: "agents") =>
    act(async () => {
      const r = await call<Group>(`/learning/groups/${g.id}/propose`, "POST", place ? { place } : {});
      return r.problem ?? "Propuesta guardada como borrador";
    });

  const base = d && (d.where === "rules" ? `/rules/versions/${d.version}` : `/governance/agents/${g.agent_id}/versions/${d.version}`);
  const examine = () =>
    act(async () => {
      const r = await call<FullVersion>(`${base}/evaluate`, "POST");
      return r.evaluation?.passed ? `${d?.version} ha superado el examen` : `${d?.version} no ha superado el examen`;
    });
  const approve = () =>
    act(async () => {
      if (d?.where === "agents") {
        await call(`${base}/promote`, "POST");
        return `${d.version} aprobada y en vigor`;
      }
      const r = await call<FullVersion>(`${base}/approve`, "POST", {});
      return r.status === "active" ? `${d?.version} aprobada y en vigor` : "Aprobación registrada";
    });
  const revert = () =>
    act(async () => {
      const r = await call<{ where: "rules" | "agents"; version: string }>(`/learning/groups/${g.id}/revert`, "POST");
      const place = r.where === "rules" ? "Reglas" : "Gobierno IA";
      return `Borrador ${r.version} creado sin este cambio. Evalúalo en ${place} y que lo apruebe otra persona`;
    });
  const dismiss = () =>
    act(async () => {
      await call(`/learning/groups/${g.id}/dismiss`, "POST", { reason });
      return "Fallo descartado";
    });

  const approvers = d?.needs.map((k) => describe(k, catalogue?.sections ?? []));
  const canExamine = d?.where === "agents" ? governs : true;
  const blocked =
    d &&
    (d.blocker ??
      (d.author === user.username
        ? "4 ojos: aprueba una persona distinta de quien pidió la propuesta."
        : d.where === "agents"
          ? governs
            ? null
            : "El prompt de un agente lo aprueba Gobierno IA."
          : approvers?.some((s) => user.roles.includes(s.approver))
            ? null
            : `Lo aprueba otro rol: ${approvers?.map((s) => APPROVER_LABEL[s.approver]).join(", ")}.`));

  return (
    <Panel
      title={g.title}
      aside={
        <span className="flex flex-wrap items-center gap-2">
          {g.effect === "WORSE" && <Badge tone="bad">Ha empeorado</Badge>}
          <Badge tone={tone}>{status}</Badge>
        </span>
      }
    >
      <div className="space-y-3 p-4 text-sm">
        <p className="text-muted">
          Dato: <strong className="text-ink">{g.label}</strong> en {KIND[g.kind] ?? g.kind}. {num(g.corrections.length)}{" "}
          {g.corrections.length === 1 ? "corrección" : "correcciones"} de {num(people)} {people === 1 ? "persona" : "personas"}.
        </p>
        {g.status !== "DISMISSED" && (
          <ol aria-label="Pasos" className="flex flex-wrap gap-1 text-xs font-semibold">
            {STEPS.map((s, i) => (
              <li
                key={s}
                aria-current={i === current ? "step" : undefined}
                className={`rounded-md px-2 py-1 ${
                  i === current ? "bg-brand text-white" : i < current ? "bg-brand-soft text-brand" : "bg-canvas text-muted"
                }`}
              >
                {s}
              </li>
            ))}
          </ol>
        )}
        {g.status === "DISMISSED" && <p>Motivo: {g.dismissed_reason}</p>}
        {g.missing && g.status === "COLLECTING" && <p>{g.missing}.</p>}
        {g.problem && canAct && <p className="rounded-md bg-warn-soft px-3 py-1.5 text-warn">{g.problem}.</p>}
        {(example || g.change) && (
          <div className="grid gap-3 md:grid-cols-2">
            {example && (
              <div className="min-w-0 rounded-md border border-line p-3">
                <h3 className="font-semibold">{g.status === "LIVE" ? "Lo que pasaba" : "Lo que pasa hoy"}</h3>
                {example.case_id && (
                  <p className="mt-1 break-words">
                    La IA leyó <strong>{show(example.read)}</strong> y lo correcto era <strong>{show(example.right)}</strong>.
                  </p>
                )}
                {example.read_phrase && <p className="mt-1 break-words text-muted">Lo sacó de: «{example.read_phrase}»</p>}
                {example.right_phrase && <p className="mt-1 break-words text-muted">Estaba en: «{example.right_phrase}»</p>}
              </div>
            )}
            {g.change && (
              <div className="min-w-0 rounded-md border border-brand bg-brand-soft p-3">
                <h3 className="font-semibold">{g.status === "LIVE" ? "El cambio" : "El cambio que se propone"}</h3>
                <p className="mt-1 break-words">
                  {PART[g.change.part]}: {g.change.texts.map((t) => `«${t}»`).join(", ")}
                </p>
                {g.change.why && <p className="mt-1 break-words">Motivo: {g.change.why}</p>}
                {g.proposed_by && <p className="mt-1 text-xs text-muted">Pedido por {person(g.proposed_by)}.</p>}
              </div>
            )}
          </div>
        )}
        {d?.exam && <ExamLine exam={d.exam} />}
        {d && d.exam?.passed && d.passed === false && (
          <p className="font-medium text-bad">El resto de la evaluación de {d.version} no se ha superado.</p>
        )}
        {d?.stale && (
          <p className="rounded-md bg-warn-soft px-3 py-1.5 text-warn">
            {d.where === "rules" ? "Las reglas han cambiado" : "El agente ha cambiado"} desde que se propuso. Hay que pedir la
            propuesta otra vez.
          </p>
        )}
        {d && <VersionLink draft={d} />}
        {g.before && g.after && g.since && (
          <Effect group={g} before={g.before} after={g.after} since={g.since} enoughAfter={enoughAfter} />
        )}
        {canAct && (
          <div className="space-y-2">
            <div className="flex flex-wrap gap-2">
              {(unsolved || (g.status === "PROPOSED" && open)) && (
                <Button
                  variant={unsolved ? "primary" : "plain"}
                  disabled={busy || (!g.in_rules && !governs)}
                  onClick={() => propose()}
                >
                  {unsolved ? "Pedir una propuesta" : "Pedir la propuesta otra vez"}
                </Button>
              )}
              {g.status === "PROPOSED" && open && g.in_rules && d?.where === "rules" && d.exam && !d.exam.passed && governs && (
                <Button disabled={busy} onClick={() => propose("agents")}>
                  Pedir una frase para el prompt
                </Button>
              )}
              {g.status === "PROPOSED" && d && !d.stale && (d.status === "draft" || d.status === "shadow") && (
                <>
                  <Button disabled={busy || !canExamine} onClick={examine}>
                    Examinar
                  </Button>
                  <Button variant="primary" disabled={busy || !!blocked} onClick={approve}>
                    Aprobar
                  </Button>
                </>
              )}
              {g.status === "LIVE" && (
                <Button disabled={busy || (g.change?.part === "prompt" && !governs)} onClick={revert}>
                  Quitar este cambio
                </Button>
              )}
              {g.status !== "LIVE" && !dismissing && <Button onClick={() => setDismissing(true)}>Descartar</Button>}
            </div>
            {unsolved && !g.in_rules && !governs && (
              <p className="text-muted">Este cambio va en el prompt de un agente: lo propone Gobierno IA.</p>
            )}
            {g.status === "PROPOSED" && d && !d.stale && d.status === "draft" && blocked && (
              <p className="text-muted">No puedes aprobarla todavía. {blocked}</p>
            )}
            {dismissing && g.status !== "LIVE" && (
              <form
                className="flex flex-wrap items-end gap-2"
                onSubmit={(e) => {
                  e.preventDefault();
                  dismiss();
                }}
              >
                <Labelled label="Motivo para descartarlo" className="flex-1 basis-56">
                  <input autoFocus value={reason} maxLength={300} onChange={(e) => setReason(e.target.value)} className={INPUT} />
                </Labelled>
                <Button type="submit" variant="danger" disabled={busy || !reason.trim()}>
                  Descartar este fallo
                </Button>
                <Button onClick={() => setDismissing(false)}>Cancelar</Button>
              </form>
            )}
          </div>
        )}
      </div>
      <details className="border-t border-line">
        <summary className="cursor-pointer px-4 py-2 text-sm font-semibold text-brand">
          Ver las correcciones ({num(g.corrections.length)})
        </summary>
        <CorrectionList rows={g.corrections} group={g} />
      </details>
    </Panel>
  );
}

function VersionLink({ draft: d }: { draft: Draft }) {
  const { user } = useSession();
  const rules = d.where === "rules";
  const text = `Ver la versión ${d.version} en ${rules ? "Reglas" : "Gobierno IA"}`;
  return (
    <p>
      {user.screens.includes(rules ? "/rules" : "/governance") ? (
        <Link href={rules ? `/rules?version=${d.version}` : "/governance"} className="font-medium text-brand underline">
          {text}
        </Link>
      ) : (
        <span className="text-muted">El borrador es la versión {d.version} de un agente, en Gobierno IA.</span>
      )}
    </p>
  );
}

function Effect({
  group: g,
  before,
  after,
  since,
  enoughAfter,
}: {
  group: Group;
  before: Rate;
  after: Rate;
  since: string;
  enoughAfter: number;
}) {
  const worse = g.effect === "WORSE";
  const rate = (r: Rate) => `${num(r.corrected)} de ${num(r.read)} lecturas corregidas`;
  return (
    <div role={worse ? "alert" : undefined} className={`rounded-md px-3 py-2 ${worse ? "bg-bad-soft text-bad" : "bg-canvas"}`}>
      <p className="font-semibold">
        {g.effect && EFFECT[g.effect]}
        {g.effect === "WAITING" && ` Hacen falta ${num(enoughAfter)} lecturas desde el cambio.`}
      </p>
      <p>En los 30 días anteriores: {rate(before)}.</p>
      <p>
        Desde que rige, el {when(since)}: {rate(after)}.
      </p>
    </div>
  );
}

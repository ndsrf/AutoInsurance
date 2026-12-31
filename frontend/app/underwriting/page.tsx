"use client";

import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import {
  CaseHeader,
  DecisionForm,
  DocumentViewer,
  Fields,
  Reasons,
  Row,
  useFocus,
} from "@/components/case";
import { MissingData } from "@/components/broker-request";
import { OfferPanel } from "@/components/offer";
import { NewerRules } from "@/components/rules/newer";
import { SaveGoldenCase } from "@/components/golden";
import { CaseHistory } from "@/components/history";
import { AskCase } from "@/components/questions";
import { Assignment } from "@/components/team";
import { Badge, Empty, ErrorNote, PageTitle, Panel, StatusBadge, Tabs } from "@/components/ui";
import { ANSWER, KIND, LINE_LOOKUP, LOOKUP, RENEWAL, RESEARCH_END, STATUS, day, eur, eur0, num, pct, show, signed, timeLeft, when } from "@/lib/format";
import { useApi, useSession } from "@/lib/session";
import type { CaseData, CaseDetail, CaseRow, RenewalProposal, Research, User } from "@/lib/types";

const TERMS: Record<string, string> = {
  suma_asegurada: "Suma asegurada",
  capital: "Capital",
  coberturas: "Coberturas",
  direccion: "Dirección",
};

/** Los expedientes anteriores al reparto no tienen Responsable: los ve toda la cola. */
const isMine = (c: CaseRow, user: User) =>
  c.review?.assignee === undefined ? user.roles.includes("underwriter") : c.assigned_to === user.username;

export default function Page() {
  const { user } = useSession();
  // Quien no suscribe no tiene cola propia: al cambiar a esa persona, empieza en «Equipo».
  return (
    <Suspense fallback={<p className="text-muted">Cargando…</p>}>
      <Workbench key={String(user.roles.includes("underwriter"))} />
    </Suspense>
  );
}

function Workbench() {
  const { user, users, lines } = useSession();
  const kinds = [...lines.map((l) => l.kind), "ENDORSEMENT", "RENEWAL"];
  const uw = kinds.join(",");
  // Desde el Resumen del área se llega con un expediente ya elegido, que puede ser de cualquiera.
  const asked = useSearchParams().get("case");
  const [view, setView] = useState<"mine" | "team" | "waiting" | "all">(
    user.roles.includes("underwriter") && !asked ? "mine" : "team",
  );
  const [kind, setKind] = useState("");
  const [picked, setPicked] = useState<string | null>(asked);
  const queue = useApi<CaseRow[]>("/cases?queue=UNDERWRITING");
  const waiting = useApi<CaseRow[]>(`/cases?kind=${uw}&status=WAITING_BROKER,OFFER_SENT`);
  const all = useApi<CaseRow[]>(view === "all" ? `/cases?kind=${uw}` : null);
  const source = { mine: queue, team: queue, waiting, all }[view];
  const own = queue.data?.filter((c) => isMine(c, user));
  const rows = (view === "mine" ? own : source.data)?.filter((c) => !kind || c.kind === kind);
  const pending = view === "mine" || view === "team";
  const responsible = (c: CaseRow) =>
    c.review?.assignee === undefined
      ? "De toda la cola"
      : (users.find((u) => u.username === c.assigned_to)?.name ?? c.assigned_to ?? "Sin asignar");
  const selected = picked ?? rows?.[0]?.id ?? null;

  return (
    <>
      <PageTitle title="Underwriter Workbench" />
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[20rem_minmax(0,1fr)]">
        <Panel className="self-start">
          <Tabs
            value={view}
            onChange={(v) => {
              setView(v);
              setPicked(null);
            }}
            options={[
              { id: "mine", label: "Mi cola", count: own?.length },
              { id: "team", label: "Equipo", count: queue.data?.length },
              { id: "waiting", label: "Esperando", count: waiting.data?.length },
              { id: "all", label: "Todos" },
            ]}
          />
          <label className="flex items-center gap-2 border-b border-line px-3 py-2 text-sm text-muted">
            Ramo
            <select
              value={kind}
              onChange={(e) => setKind(e.target.value)}
              className="flex-1 rounded-md border border-line bg-surface px-2 py-1 text-ink"
            >
              <option value="">Todos</option>
              {kinds.map((k) => (
                <option key={k} value={k}>
                  {KIND[k]}
                </option>
              ))}
            </select>
          </label>
          {source.error && <ErrorNote>{source.error}</ErrorNote>}
          {rows?.length === 0 && (
            <Empty>
              {view === "mine" && queue.data?.length
                ? "No tienes nada asignado. En «Equipo» está lo que llevan los demás."
                : pending
                ? "No hay nada pendiente. Lanza «Property con confianza baja» desde el simulador."
                : view === "waiting"
                  ? "Ningún expediente espera al bróker. Lanza «Property auto-aprobable» desde el simulador para enviar una oferta."
                  : "Todavía no hay expedientes."}
            </Empty>
          )}
          <ul className="max-h-[75vh] divide-y divide-line overflow-y-auto">
            {rows?.map((c) => (
              <li key={c.id}>
                <button
                  type="button"
                  aria-pressed={c.id === selected}
                  onClick={() => setPicked(c.id)}
                  className={`w-full px-3 py-2.5 text-left text-sm ${
                    c.id === selected ? "bg-brand-soft" : "hover:bg-canvas"
                  }`}
                >
                  <span className="flex items-baseline justify-between gap-2">
                    <span className="truncate font-semibold">{c.title}</span>
                    <span className="shrink-0 text-xs text-muted">{KIND[c.kind]}</span>
                  </span>
                  <span className="mt-0.5 flex justify-between gap-2 text-xs text-muted">
                    <span>{c.id}</span>
                    <span>{eur0(c.amount)}</span>
                  </span>
                  {pending ? (
                    <span className="mt-1 block text-xs">
                      {view === "team" && (
                        <span className={`block ${c.review?.assignee === null ? "font-semibold text-bad" : "text-muted"}`}>
                          {responsible(c)}
                        </span>
                      )}
                      <span className="line-clamp-2">{c.reasons[0]}</span>
                      <span className={c.sla_breached ? "font-semibold text-bad" : "font-semibold text-warn"}>
                        {c.sla_breached ? "SLA vencido" : `Quedan ${timeLeft(c.sla_due_at)}`}
                      </span>
                    </span>
                  ) : (
                    <span className="mt-1 block text-xs">
                      {view === "waiting" ? (
                        `${STATUS[c.status][0]}, hasta el ${when(c.waiting_until)}`
                      ) : (
                        <StatusBadge status={c.status} />
                      )}
                    </span>
                  )}
                </button>
              </li>
            ))}
          </ul>
        </Panel>
        {selected ? <Detail key={selected} id={selected} /> : <Panel><Empty>Elige un expediente.</Empty></Panel>}
      </div>
    </>
  );
}

/** Lo que contestó la fuente, en una frase. */
function answer({ refused, result: r }: Research["steps"][number]): string {
  if (refused) return `No se hizo. ${refused}`;
  if (!r) return "La fuente no respondió";
  if (!r.found) return "Sin resultados";
  if (r.codes) return r.codes.map((c) => `${c.code} ${c.label}`).join("; ");
  if (r.favourable !== undefined) {
    return `${r.favourable ? "Favorable" : "Desfavorable"} (${r.date})${r.notes ? `. ${r.notes}` : ""}`;
  }
  const hazards = r.hazards?.length ? `Peligros: ${r.hazards.join(", ")}` : "Sin peligros";
  return `${r.label}. ${r.tariff_class ? `Clase de tarifa: ${r.tariff_class}` : "Sin clase de tarifa"}. ${hazards}`;
}

function ResearchPanel({ research, activity }: { research: Research; activity?: { code: string; label: string } }) {
  return (
    <Panel
      title="Qué ha consultado el agente"
      aside={<span className="text-xs text-muted">{RESEARCH_END[research.end] ?? research.end}</span>}
    >
      <p className="px-4 pt-3 text-sm">
        {activity
          ? `Las reglas han clasificado la actividad como ${activity.label} (CNAE ${activity.code}).`
          : "Las reglas no han podido clasificar la actividad. La prima usa la tasa de una actividad sin clasificar."}
      </p>
      <ol className="space-y-3 px-4 py-3 text-sm">
        {research.steps.map((s, i) => (
          <li key={i}>
            <p className="font-medium">
              {i + 1}. {LOOKUP[s.tool] ?? s.tool}
              {s.argument && `: ${s.argument}`}
            </p>
            <p className={s.refused || !s.result ? "text-warn" : ""}>{answer(s)}</p>
            {s.why && <p className="text-xs text-muted">Motivo del agente: {s.why}</p>}
          </li>
        ))}
      </ol>
    </Panel>
  );
}

function RenewalPanel({ renewal: r, policy }: { renewal: RenewalProposal; policy: CaseData["policy"] }) {
  const [label, tone] = RENEWAL[r.outcome];
  return (
    <Panel title="Propuesta de renovación" aside={<Badge tone={tone}>{label}</Badge>}>
      <dl className="py-2">
        <Row label="Póliza">{policy?.id}</Row>
        {policy?.effective_to && <Row label="Vence">{day(policy.effective_to)}</Row>}
        <Row label="Último día para no renovar">{day(r.notice_limit)}</Row>
        <Row label="Siniestros del periodo">{num(r.claims.count)}</Row>
        {r.claims.count > 0 && (
          <Row label="Coste y siniestralidad">
            {eur(r.claims.amount)}, {pct(r.claims.ratio)} de la prima
          </Row>
        )}
        {r.claims.open > 0 && <Row label="Todavía abiertos">{num(r.claims.open)}</Row>}
        {r.claims.siu > 0 && <Row label="Investigados por SIU">{num(r.claims.siu)}</Row>}
        <Row label="Prima actual">{eur(r.premium_before)}</Row>
        <Row label={r.outcome === "LAPSE" ? "Prima si se renueva" : "Prima propuesta"}>
          {r.premium === null ? "Sin calcular" : `${eur(r.premium)} (${signed(r.premium / r.premium_before - 1)})`}
        </Row>
        {r.loading > 0 && <Row label="Recargo incluido">{pct(r.loading)}</Row>}
        <Row label="Franquicia">
          {r.deductible === r.deductible_before ? eur(r.deductible) : `${eur(r.deductible_before)} ahora, ${eur(r.deductible)} propuesta`}
        </Row>
      </dl>
    </Panel>
  );
}

function Detail({ id }: { id: string }) {
  const { data: c, error, reload } = useApi<CaseDetail>(`/cases/${id}`);
  const [focus, setFocus] = useFocus(c);
  if (error) return <ErrorNote>{error}</ErrorNote>;
  if (!c) return <Panel><Empty>Cargando…</Empty></Panel>;
  const { enrichment: en, rating, diff } = c.data;
  const { geo, building, losses, actuarial, lookups } = en ?? {};

  return (
    <div className="grid min-w-0 grid-cols-1 gap-4 2xl:grid-cols-[minmax(0,1fr)_minmax(0,25rem)]">
      <div className="min-w-0 space-y-4">
        <Panel>
          <CaseHeader c={c} />
        </Panel>
        <DocumentViewer c={c} focus={focus} onFocus={setFocus} />
      </div>
      <div className="min-w-0 space-y-4">
        <Reasons c={c} />
        {c.data.renewal && <RenewalPanel renewal={c.data.renewal} policy={c.data.policy} />}
        <AskCase key={`ask-${c.id}`} c={c} onFocus={setFocus} />
        {diff && (
          <Panel title="Cambios sobre la póliza vigente">
            <div className="space-y-3 px-4 py-3 text-sm">
              {diff.length === 0 && <p className="text-muted">Sin cambios.</p>}
              {diff.map((d) => (
                <div key={d.field}>
                  <p className="text-muted">{TERMS[d.field] ?? d.field}</p>
                  <p className="rounded bg-bad-soft px-2 py-0.5 text-bad line-through">{show(d.before)}</p>
                  <p className="mt-1 rounded bg-ok-soft px-2 py-0.5 font-medium text-ok">{show(d.after)}</p>
                </div>
              ))}
              <p className="font-medium">
                {c.data.premium_delta == null
                  ? "Variación de prima sin calcular"
                  : `Prima: ${eur(c.data.premium_before)} más ${eur(c.data.premium_delta)}`}
              </p>
            </div>
          </Panel>
        )}
        <MissingData key={c.id} c={c} onFocus={setFocus} reload={reload} />
        <NewerRules key={`rules-${c.id}`} c={c} reload={reload} />
        <OfferPanel key={`offer-${c.id}`} c={c} reload={reload} />
        <DecisionForm c={c} reload={reload} />
        <Assignment key={`${c.id}-${c.assigned_to}`} c={c} reload={reload} />
        <Fields c={c} focus={focus} onFocus={setFocus} reload={reload} />
        {en && Object.keys(en).length > 0 && (
          <Panel title="Comprobaciones internas">
            <dl className="py-2">
              {geo && !geo.found && <Row label="Geolocalización">Dirección no reconocida</Row>}
              {geo?.found === true && (
                <>
                  <Row label="Inundación">{show(geo.flood)}</Row>
                  <Row label="Incendio en la zona">{show(geo.fire)}</Row>
                  <Row label="Parque de bomberos">{show(geo.fire_station_km)} km</Row>
                </>
              )}
              {building?.found === true && (
                <Row label="Catastro">
                  {show(building.type)}, {String(building.year)}
                </Row>
              )}
              {losses && (
                <Row label="Siniestros previos">
                  {show(losses.count)} en {show(losses.years)} años
                </Row>
              )}
              {Object.entries((lookups ?? {}) as Record<string, Record<string, unknown>>).map(([name, found]) => {
                // Una Herramienta trae escrito cómo se llaman sus datos.
                const labels = (found.labels ?? ANSWER) as Record<string, string>;
                return found.found === false ? (
                  <Row key={name} label={String(found.label ?? LINE_LOOKUP[name] ?? name)}>
                    {found.failed ? "No ha contestado bien" : "Sin respuesta"}
                  </Row>
                ) : (
                  Object.entries(found)
                    .filter(([key]) => key in labels)
                    .map(([key, value]) => (
                      <Row key={`${name}-${key}`} label={labels[key]}>
                        {show(value)}
                      </Row>
                    ))
                );
              })}
              {actuarial && (
                <Row label="Mortalidad anual">
                  {actuarial.found ? `${show(actuarial.qx_per_mille)} por mil` : "Fuera de tablas"}
                </Row>
              )}
            </dl>
          </Panel>
        )}
        {en?.research && <ResearchPanel research={en.research} activity={en.activity} />}
        {rating === null && (
          <Panel title="Prima calculada por reglas">
            {(c.data.product || c.rules_version) && (
              <dl className="pt-2">
                {c.data.product && <Row label="Tarifa">{c.data.product.version}</Row>}
                {c.rules_version && <Row label="Reglas">{c.rules_version}</Row>}
              </dl>
            )}
            <p className="px-4 py-3 text-sm text-warn">
              Sin calcular: falta un dato que la tarifa necesita. Complétalo o pídelo en «Datos que faltan».
            </p>
          </Panel>
        )}
        {rating && (
          <Panel
            title="Prima calculada por reglas"
            aside={<span className="font-semibold">{eur(c.premium && !diff && !c.data.renewal && !c.data.offers?.length ? c.premium : rating.premium)}</span>}
          >
            <dl className="py-2">
              {rating.breakdown.map((s) => (
                <Row key={s.label} label={s.label}>
                  × {s.factor.toLocaleString("es-ES", { maximumFractionDigits: 4 })}
                </Row>
              ))}
              {c.data.product && <Row label="Tarifa">{c.data.product.version}</Row>}
              {c.rules_version && <Row label="Reglas">{c.rules_version}</Row>}
              <Row label="Perfil de riesgo">{rating.risk_profile}</Row>
            </dl>
          </Panel>
        )}
        <SaveGoldenCase c={c} />
        <CaseHistory id={c.id} policy={c.policy_id} />
      </div>
    </div>
  );
}

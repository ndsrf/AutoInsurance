"use client";

import Link from "next/link";
import { useState } from "react";
import { ExamLine } from "@/components/learning/exam";
import type { Exam } from "@/components/learning/model";
import { Badge, Button, Cell, Empty, ErrorNote, PageTitle, Panel, Table, Tabs } from "@/components/ui";
import { EVENT, LOOKUP, RESEARCH_END, RIGHT_TYPE, ROUTE, STEP, num, pct, show, when } from "@/lib/format";
import { isReadOnly, useAction, useApi, useSession } from "@/lib/session";

interface Evaluation {
  /** En la Investigación, `field_accuracy` son las Consultas necesarias que se hicieron. */
  kind?: "research" | "classification" | "language";
  cases: number;
  field_accuracy: number;
  route_accuracy: number;
  unsafe_approvals: string[];
  passed: boolean;
  note?: string;
  /** Solo en un borrador que sale del Aprendizaje. */
  learning?: Exam;
  /** En la Clasificación y los agentes de apoyo: aciertos por tipo, los de la versión activa y los que empeoran. */
  types?: Record<string, { cases: number; right: number }>;
  active?: Record<string, number>;
  worse?: string[];
  medical_missed?: string[];
  /** Solo en los agentes de apoyo: los fallos que ningún acierto compensa. */
  critical?: string[];
  /** Solo en los agentes de apoyo: cómo clasifica los documentos la Clasificación trabajando con esta versión. */
  sorting?: { field_accuracy: number; passed: boolean };
  /** Solo en los agentes que leen: acierto por formato frente a la versión activa. */
  reading?: {
    cases: number;
    field_accuracy: number;
    layouts: Record<string, { cases: number; fields: number; right: number }>;
    active: Record<string, number>;
    worse: string[];
    newly_invented: string[];
    passed: boolean;
    results: {
      id: string;
      title: string;
      layout: string;
      wrong: Record<string, { step: string; invented: boolean }>;
    }[];
  };
  results: {
    id: string;
    title: string;
    expected: string;
    got: string;
    ok: boolean;
    wrong_fields: Record<string, { expected: unknown; got: unknown }>;
    missing_lookups?: string[];
    end?: string;
  }[];
}

interface Version {
  version: string;
  status: "draft" | "trial" | "shadow" | "active" | "retired";
  model: string;
  prompt_version: string;
  prompt_template: string;
  thresholds: Record<string, number>;
  tool_allowlist: string[];
  notes: string;
  created_by: string;
  responsible: string | null;
  evaluation: Evaluation | null;
  provider: string;
}

interface Agent {
  shadow: { compared: number; differ: number } | null;
  agent_id: string;
  step: "classification" | "ingestion" | "interpretation" | "research" | "verification" | "privacy" | "mail" | "matching" | "offer" | "questions" | "learning" | null;
  label: string;
  kill_switch: { engaged: boolean; changed_by: string | null; changed_at: string };
  versions: Version[];
  usage: { calls: number; tokens: number; latency_ms: number; cost_usd: number };
}

interface Runtime {
  mock_llm: boolean;
  /** El modo de pruebas de la demo. */
  playground: boolean;
  /** Los proveedores que pueden recibir un documento con los datos personales sin ocultar. */
  privacy_providers: string[];
  /** Los modelos que se conocen, con lo que hace cada uno si es simulado. */
  providers: Record<string, { available: boolean; models?: Record<string, string> }>;
}

interface Customer {
  ref: string;
  display_name: string;
  shredded_at: string | null;
  shredded_by: string | null;
  cases: { id: string; namespace: string; open: boolean }[];
}

interface Proof {
  case_id: string;
  key_id: string;
  cipher: string;
  ciphertext: string;
  plaintext: string | null;
  readable: boolean;
}

interface AuditRow {
  id: number;
  case_id: string | null;
  actor: string;
  event: string;
  details: Record<string, unknown>;
  at: string;
}

interface WormObject {
  name: string;
  size: number;
  mode: string | null;
  retain_until: string | null;
}

const THRESHOLD: Record<string, string> = {
  min_confidence: "Confianza mínima (0 a 1)",
  qa_sampling_rate: "Proporción de muestreo QA (0 a 1)",
  sla_seconds: "Plazo de SLA (segundos)",
  broker_wait_seconds: "Espera al bróker (segundos)",
  token_budget: "Presupuesto de tokens",
  max_lookups: "Máximo de Consultas",
  max_seconds: "Tiempo máximo (segundos)",
  poll_seconds: "Intervalo de consulta al banco (segundos)",
  max_wait_seconds: "Espera máxima de fondos (segundos)",
};
const VERSION_STATUS = {
  draft: ["Borrador", "idle"],
  trial: ["En pruebas", "warn"],
  shadow: ["Shadow", "info"],
  active: ["Activa", "ok"],
  retired: ["Retirada", "idle"],
} as const;
const PROVIDER: Record<string, string> = {
  anthropic: "Anthropic",
  openai: "OpenAI",
  ollama: "Ollama (local)",
  mock: "Simulado",
};
const usd = new Intl.NumberFormat("es-ES", { style: "currency", currency: "USD", maximumFractionDigits: 4 });
/** «evaluation.cnae 1071» -> «Ficha CNAE 1071». */
const lookupName = (text: string) => {
  const [tool, argument] = text.split(" ");
  return [LOOKUP[tool] ?? tool, argument].filter(Boolean).join(" ");
};
const result = (name: string) => ROUTE[name] ?? RIGHT_TYPE[name] ?? name;
const longDate = (iso: string | null) =>
  iso ? new Intl.DateTimeFormat("es-ES", { dateStyle: "medium", timeStyle: "short" }).format(new Date(iso)) : "–";
const field = "mt-1 w-full rounded-md border border-line bg-surface px-2 py-1.5";

const STEPS = [
  {
    step: "privacy",
    title: "Privacidad",
    text: "Encuentra los datos personales que hay que ocultar antes de que otro agente vea el texto, y dice si habla de salud.",
  },
  {
    step: "mail",
    title: "Correo",
    text: "Separa lo que escribe el bróker de los mensajes que arrastra, y busca su referencia.",
  },
  {
    step: "classification",
    title: "Clasificación",
    text: "Dice qué es cada documento que llega sin un formato conocido. Si duda, lo mira una persona.",
  },
  {
    step: "ingestion",
    title: "Paso 1: Ingesta",
    text: "Localiza en el documento o en el correo el fragmento donde está cada dato. Es la misma para todos los ramos.",
  },
  {
    step: "interpretation",
    title: "Paso 2: Interpretación",
    text: "Dice qué vale cada dato a partir de esos fragmentos. Hay una por tipo de solicitud.",
  },
  {
    step: "verification",
    title: "Paso 3: Comprobación",
    text: "Mira si cada cita dice de verdad el valor leído, y busca los datos que se han quedado sin leer.",
  },
  {
    step: "matching",
    title: "Encaje en las reglas",
    text: "Dice qué palabras de las reglas de la Compañía describen lo que ha escrito el bróker. Si no coincide con lo escrito y cambia algo, decide una persona.",
  },
  {
    step: "research",
    title: "Investigación",
    text: "Elige qué consultar cuando la tarifa no reconoce una actividad. Solo puede usar su lista; el precio lo ponen las reglas.",
  },
  {
    step: "offer",
    title: "Ofertas",
    text: "Dice qué contesta el bróker a una oferta. Emitir, enviar otra o avisar a una persona lo decide el código.",
  },
  {
    step: "questions",
    title: "Preguntas",
    text: "Contesta a quien tiene un expediente delante, con la cita de cada frase. No decide ni cambia nada, y lo que no puede citar no se enseña.",
  },
  {
    step: "learning",
    title: "Aprendizaje",
    text: "Junta las correcciones del mismo fallo y propone el cambio más pequeño que lo arregla. No lo aplica: lo aprueba una persona.",
  },
  { step: null, title: "Sin lectura", text: "No leen documentos de expedientes." },
] as const;

type Tab = "agents" | "privacy" | "audit";

export default function Governance() {
  const [tab, setTab] = useState<Tab>("agents");
  return (
    <div className="space-y-4">
      <PageTitle title="Gobierno IA" />
      <Tabs
        value={tab}
        onChange={setTab}
        options={[
          { id: "agents", label: "Agentes" },
          { id: "privacy", label: "Privacidad" },
          { id: "audit", label: "Auditoría" },
        ]}
      />
      {tab === "agents" && <Agents />}
      {tab === "privacy" && <Privacy />}
      {tab === "audit" && <Audit />}
    </div>
  );
}

function useName() {
  const { users } = useSession();
  return (u: string | null) => users.find((x) => x.username === u)?.name ?? u ?? "–";
}

function Agents() {
  const agents = useApi<Agent[]>("/governance/agents");
  const runtime = useApi<Runtime>("/governance/runtime", 30000);
  const mock = runtime.data?.mock_llm;

  return (
    <div className="space-y-4">
      {runtime.error && <ErrorNote>{runtime.error}</ErrorNote>}
      {mock !== undefined && (
        <p className={`rounded-md px-4 py-2.5 text-sm ${mock ? "bg-warn-soft text-warn" : "bg-brand-soft text-brand"}`}>
          {mock
            ? "Los agentes usan modelos simulados: no se llama a ningún proveedor de IA, salvo a Ollama si un agente tiene un modelo local. El coste mostrado es lo que habría costado el modelo registrado."
            : "Los agentes están usando un proveedor de IA real. El coste es una estimación según los tokens consumidos."}
        </p>
      )}
      <p className="text-sm text-muted">
        Las sumas, primas, edades y topes que se pueden aprobar sin una persona los fija la compañía en{" "}
        <Link href="/rules" className="font-medium text-brand underline">
          Reglas
        </Link>
        .
      </p>
      {agents.error && <ErrorNote>{agents.error}</ErrorNote>}
      {!agents.data && !agents.error && <Empty>Cargando…</Empty>}
      {agents.data?.length === 0 && <Empty>No hay agentes registrados.</Empty>}
      {agents.data &&
        STEPS.map(({ step, title, text }) => {
          const mine = agents.data?.filter((a) => a.step === step) ?? [];
          if (!mine.length) return null;
          return (
            <section key={title} aria-label={title} className="space-y-2">
              <h2 className="text-base font-semibold">{title}</h2>
              <p className="text-sm text-muted">{text}</p>
              <div className={`grid items-start gap-4 ${mine.length > 1 ? "xl:grid-cols-2" : ""}`}>
                {mine.map((a) => (
                  <AgentPanel key={a.agent_id} agent={a} runtime={runtime.data} reload={agents.reload} />
                ))}
              </div>
            </section>
          );
        })}
    </div>
  );
}

function AgentPanel({
  agent,
  runtime,
  reload,
}: {
  agent: Agent;
  runtime?: Runtime | null;
  reload: () => Promise<void>;
}) {
  const mock = runtime?.mock_llm;
  const { user, call } = useSession();
  const canEdit = !isReadOnly(user);
  const { busy, run } = useAction();
  const name = useName();
  const [showVersions, setShowVersions] = useState(false);
  const [drafting, setDrafting] = useState(false);
  const [trying, setTrying] = useState(false);
  const active = agent.versions.find((v) => v.status === "active");
  const trial = runtime?.playground ? agent.versions.find((v) => v.status === "trial") : undefined;
  const { engaged, changed_by, changed_at } = agent.kill_switch;
  const u = agent.usage;

  const toggle = () =>
    run(async () => {
      await call(`/governance/kill-switches/${agent.agent_id}`, "PUT", { engaged: !engaged });
      await reload();
      return engaged ? `Agente ${agent.label} reactivado` : `Agente ${agent.label} en pausa`;
    });

  const stop = () =>
    run(async () => {
      await call(`/governance/agents/${agent.agent_id}/trial`, "DELETE");
      await reload();
      return `${agent.label} vuelve a la versión activa`;
    });

  return (
    <Panel
      title={agent.label}
      aside={<span className="text-xs text-muted">{agent.agent_id}</span>}
      className="min-w-0"
    >
      <div
        className={`flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 ${engaged ? "bg-bad-soft text-bad" : ""}`}
      >
        <div className="text-sm">
          <p className={`text-lg font-semibold ${engaged ? "" : "text-ok"}`}>{engaged ? "En pausa" : "Activo"}</p>
          <p className="text-xs">
            {changed_by ? `Cambiado por ${name(changed_by)}, ${when(changed_at)}` : "Sin cambios desde el arranque"}
          </p>
        </div>
        {canEdit && (
          <Button variant={engaged ? "primary" : "danger"} disabled={busy} onClick={toggle}>
            {engaged ? "Reactivar" : "Pausar"}
          </Button>
        )}
      </div>
      {trial && (
        <div className="flex flex-wrap items-center justify-between gap-2 bg-warn-soft px-4 py-2.5 text-sm text-warn">
          <p>
            En pruebas: <strong>{trial.model}</strong> ({PROVIDER[trial.provider]}, {trial.version}). Los expedientes nuevos
            usan este modelo en lugar de la versión activa.
          </p>
          {canEdit && (
            <Button disabled={busy} onClick={stop}>
              Terminar la prueba
            </Button>
          )}
        </div>
      )}
      <dl className="grid grid-cols-2 gap-x-4 gap-y-2 border-t border-line px-4 py-3 text-sm sm:grid-cols-3">
        {[
          ["Versión activa", active?.version ?? "–"],
          ["Modelo", active?.model ?? "–"],
          ["Versión del prompt", active?.prompt_version ?? "–"],
          ["Responsable", active?.responsible ? name(active.responsible) : "Sin nombrar"],
          ["Llamadas", num(u.calls)],
          ["Tokens", num(u.tokens)],
          ["Latencia media", `${num(u.latency_ms)} ms`],
          [mock ? "Coste equivalente" : "Coste estimado", usd.format(u.cost_usd)],
        ].map(([label, value]) => (
          <div key={label} className="min-w-0">
            <dt className="text-muted">{label}</dt>
            <dd className="font-medium break-words">{value}</dd>
          </div>
        ))}
      </dl>
      {agent.step === "privacy" && active && runtime && (
        <WhoSees provider={trial?.provider ?? active.provider} runtime={runtime} />
      )}
      {agent.step === "research" && active && (
        <p className="border-t border-line px-4 py-2.5 text-sm">
          <span className="text-muted">Consultas permitidas: </span>
          {active.tool_allowlist.map((t) => LOOKUP[t] ?? t).join(", ") || "ninguna"}
        </p>
      )}
      <div className="flex flex-wrap gap-2 border-t border-line px-4 py-2.5">
        <Button aria-expanded={showVersions} onClick={() => setShowVersions(!showVersions)}>
          {showVersions ? "Ocultar versiones" : `Ver versiones (${agent.versions.length})`}
        </Button>
        {canEdit && active && (
          <Button aria-expanded={drafting} onClick={() => setDrafting(!drafting)}>
            {drafting ? "Descartar formulario" : "Nuevo borrador"}
          </Button>
        )}
        {canEdit && agent.step && runtime?.playground && (
          <Button aria-expanded={trying} onClick={() => setTrying(!trying)}>
            {trying ? "Cerrar pruebas" : "Probar otro modelo"}
          </Button>
        )}
      </div>
      {trying && runtime && (
        <TrialForm
          agent={agent}
          runtime={runtime}
          onDone={async () => {
            setTrying(false);
            await reload();
          }}
        />
      )}
      {drafting && active && runtime && (
        <DraftForm
          agentId={agent.agent_id}
          active={active}
          runtime={runtime}
          onDone={async () => {
            setDrafting(false);
            setShowVersions(true);
            await reload();
          }}
        />
      )}
      {showVersions && <Versions agent={agent} playground={!!runtime?.playground} reload={reload} />}
    </Panel>
  );
}

/** Privacidad es la única que recibe el texto antes de ocultar los nombres: qué modelo se elige importa más que en las demás. */
function WhoSees({ provider, runtime }: { provider: string; runtime: Runtime }) {
  const box = "mx-4 mb-3 rounded-md px-3 py-2 text-sm";
  if (provider === "ollama" || provider === "mock")
    return <p className={`${box} bg-brand-soft text-brand`}>El texto se revisa en vuestras máquinas y no sale de ellas.</p>;
  if (runtime.privacy_providers.includes(provider))
    return (
      <p role="alert" className={`${box} bg-warn-soft text-warn`}>
        {PROVIDER[provider]} recibe los documentos con nombres, direcciones y datos de salud sin ocultar. Elige un modelo
        local si no queréis que salgan.
      </p>
    );
  return (
    <p className={`${box} bg-warn-soft text-warn`}>
      {PROVIDER[provider]} no está autorizado a ver datos personales sin ocultar.{" "}
      {runtime.mock_llm
        ? "Ahora trabaja un modelo simulado. Con uno real, este agente no se usaría y solo ocultaría el detector local."
        : "Este agente no se usa: solo oculta el detector local, y todo documento se trata como si llevara datos de salud."}{" "}
      Elige un modelo local o autorízalo al arrancar con PII_PROVIDERS.
    </p>
  );
}

/** Un modelo simulado o local en lugar de la versión activa, sin pasar por el Golden Dataset. */
function TrialForm({ agent, runtime, onDone }: { agent: Agent; runtime: Runtime; onDone: () => Promise<void> }) {
  const { call } = useSession();
  const { busy, run } = useAction();
  const options = ["mock", "ollama"].map((p) => ({ provider: p, models: runtime.providers[p]?.models ?? {} }));
  const [chosen, setChosen] = useState("mock/inventor");
  const at = chosen.indexOf("/");
  const [provider, model] = [chosen.slice(0, at), chosen.slice(at + 1)];
  const about = runtime.providers[provider]?.models?.[model];
  const local = runtime.providers.ollama;

  const start = () =>
    run(async () => {
      await call(`/governance/agents/${agent.agent_id}/trial`, "POST", { provider, model });
      await onDone();
      return `${agent.label} trabaja ahora con ${model}`;
    });

  return (
    <form
      className="space-y-3 border-t border-line p-4 text-sm"
      onSubmit={(e) => {
        e.preventDefault();
        start();
      }}
    >
      <label className="block">
        <span className="text-muted">Modelo</span>
        <select value={chosen} onChange={(e) => setChosen(e.target.value)} className={field}>
          {options.map(
            (o) =>
              Object.keys(o.models).length > 0 && (
                <optgroup key={o.provider} label={PROVIDER[o.provider]}>
                  {Object.keys(o.models).map((m) => (
                    <option key={m} value={`${o.provider}/${m}`}>
                      {m}
                    </option>
                  ))}
                </optgroup>
              ),
          )}
        </select>
      </label>
      {about && <p>{about}.</p>}
      <p className="text-xs text-muted">
        La versión activa no cambia. Solo se nota con documentos que lee la IA: un escaneado, una carta o un correo. Los
        formatos conocidos los lee el código.
        {!local?.available && " Para usar un modelo local, arranca Ollama con «make ollama»."}
        {local?.available && !Object.keys(local.models ?? {}).length && " Ollama responde, pero no tiene modelos descargados."}
      </p>
      <Button type="submit" variant="primary" disabled={busy}>
        Empezar la prueba
      </Button>
    </form>
  );
}

function Versions({
  agent,
  playground,
  reload,
}: {
  agent: Agent;
  playground: boolean;
  reload: () => Promise<void>;
}) {
  const { user, call } = useSession();
  const { busy, run } = useAction();
  const name = useName();

  const act = (v: Version, action: "evaluate" | "shadow" | "promote") =>
    run(async () => {
      const row = await call<Version>(`/governance/agents/${agent.agent_id}/versions/${v.version}/${action}`, "POST");
      await reload();
      if (action === "shadow") return `${v.version} en modo Shadow`;
      if (action === "promote") return `${v.version} promocionada`;
      return row.evaluation?.passed
        ? `${v.version} ha superado la evaluación`
        : `${v.version} no ha superado la evaluación`;
    });

  const tryOut = (v: Version) =>
    run(async () => {
      await call(`/governance/agents/${agent.agent_id}/trial`, "POST", { version: v.version });
      await reload();
      return `${v.version} en pruebas`;
    });

  return (
    <div className="border-t border-line">
      {agent.shadow && (
        <p className="px-4 py-2 text-sm text-muted">
          Shadow: {agent.shadow.compared} expedientes comparados, {agent.shadow.differ} con otra decisión.
        </p>
      )}
      <Table head={["Versión", "Estado", "Autor", "Evaluación", "Acciones"]}>
        {agent.versions.map((v) => {
          const [label, tone] = VERSION_STATUS[v.status] ?? [v.status, "idle"];
          const e = v.evaluation;
          const candidate = !isReadOnly(user) && (v.status === "draft" || v.status === "shadow");
          const simulated = v.provider === "mock";
          return (
            <tr key={v.version}>
              <Cell>
                <span className="font-semibold">{v.version}</span>
                <span className="block text-xs text-muted">{simulated ? `Simulado: ${v.model}` : v.model}</span>
                {v.notes && <span className="block min-w-24 text-xs text-muted">{v.notes}</span>}
              </Cell>
              <Cell>
                <Badge tone={tone}>{label}</Badge>
              </Cell>
              <Cell className="whitespace-nowrap">{name(v.created_by)}</Cell>
              <Cell className="min-w-56">
                {!e ? (
                  <span className="text-muted">Sin evaluar</span>
                ) : (
                  <>
                    <Badge tone={e.passed ? "ok" : "bad"}>{e.passed ? "Superada" : "No superada"}</Badge>
                    {e.types ? (
                      <TypesReport e={e} types={e.types} />
                    ) : (
                      <span className="mt-1 block text-xs text-muted">
                        {e.kind === "research" ? "Consultas necesarias" : "Campos"} {pct(e.field_accuracy, 1)}, decisiones{" "}
                        {pct(e.route_accuracy, 1)}, aprobaciones indebidas {e.unsafe_approvals.length}
                      </span>
                    )}
                    {e.reading && <ReadingReport r={e.reading} />}
                    {e.learning && (
                      <div className="mt-2 text-xs">
                        <ExamLine exam={e.learning} />
                      </div>
                    )}
                    {e.note && <span className="mt-1 block text-xs text-bad">{e.note}. No se puede promocionar.</span>}
                    {!e.passed && (
                      <ul className="mt-2 space-y-1 text-xs">
                        {e.results
                          .filter((r) => !r.ok)
                          .map((r) => (
                            <li key={r.id} className="rounded bg-bad-soft px-2 py-1 text-bad">
                              <span className="font-semibold">{r.title}</span>
                              {r.expected !== r.got && (
                                <span className="block">
                                Se esperaba {result(r.expected)}, se obtuvo {result(r.got)}
                              </span>
                              )}
                              {Object.keys(r.wrong_fields).length > 0 && (
                                <span className="block">Campos mal leídos: {Object.keys(r.wrong_fields).join(", ")}</span>
                              )}
                              {r.missing_lookups && r.missing_lookups.length > 0 && (
                                <span className="block">Sin consultar: {r.missing_lookups.map(lookupName).join(", ")}</span>
                              )}
                              {r.end && r.end !== "DONE" && <span className="block">{RESEARCH_END[r.end] ?? r.end}</span>}
                            </li>
                          ))}
                      </ul>
                    )}
                  </>
                )}
              </Cell>
              <Cell>
                {candidate && (
                  <div className="flex flex-col items-start gap-1.5 whitespace-nowrap">
                    <Button disabled={busy} onClick={() => act(v, "evaluate")}>
                      Evaluar
                    </Button>
                    {v.status === "draft" && e?.passed && !simulated && (
                      <Button disabled={busy} onClick={() => act(v, "shadow")}>
                        Pasar a Shadow
                      </Button>
                    )}
                    {playground && v.status === "draft" && ["mock", "ollama"].includes(v.provider) && (
                      <Button disabled={busy} onClick={() => tryOut(v)}>
                        Probar
                      </Button>
                    )}
                    {e?.passed && !simulated && (
                      <Button variant="primary" disabled={busy} onClick={() => act(v, "promote")}>
                        Promocionar
                      </Button>
                    )}
                  </div>
                )}
              </Cell>
            </tr>
          );
        })}
      </Table>
    </div>
  );
}

/** Acierto por tipo. En rojo, los que bloquean: peor que la versión activa o un fallo que no se admite. */
function TypesReport({ e, types }: { e: Evaluation; types: NonNullable<Evaluation["types"]> }) {
  const worse = e.worse ?? [];
  const missed = e.medical_missed ?? [];
  const critical = e.critical ?? [];
  const language = e.kind === "language";
  return (
    <div className="mt-1 text-xs text-muted">
      <p className="font-medium">
        {language ? "Respuestas" : "Tipos"}: {pct(e.field_accuracy, 1)} en {num(e.cases)}{" "}
        {language ? "preguntas" : "documentos"}
      </p>
      <ul className="mt-1">
        {Object.entries(types).map(([name, g]) => (
          <li
            key={name}
            className={worse.includes(name) || (name === "MEDICAL" && missed.length) ? "font-semibold text-bad" : ""}
          >
            {result(name)}: {num(g.right)} de {num(g.cases)}
            {e.active?.[name] !== undefined && ` (la activa, ${num(e.active[name])})`}
          </li>
        ))}
      </ul>
      {worse.length + missed.length + critical.length > 0 && (
        <p className="mt-1 font-medium text-bad">
          {[
            worse.length > 0 && "Acierta menos que la versión activa en algún tipo",
            missed.length > 0 && "Falla un documento médico",
            critical.length > 0 && `Tiene ${num(critical.length)} fallos que no se admiten`,
          ]
            .filter(Boolean)
            .join(". ")}
          . No se puede promocionar.
        </p>
      )}
      {e.sorting && (
        <p className={`mt-1 ${e.sorting.passed ? "" : "font-medium text-bad"}`}>
          Clasificación con esta versión: {pct(e.sorting.field_accuracy, 1)}
        </p>
      )}
    </div>
  );
}

/** Acierto por formato. En rojo, los que bloquean: leen peor que la versión activa o inventan un valor. */
function ReadingReport({ r }: { r: NonNullable<Evaluation["reading"]> }) {
  const failed = r.results.filter((x) => Object.keys(x.wrong).length > 0);
  return (
    <div className="mt-2 text-xs">
      <p className="font-medium">
        Lectura: {pct(r.field_accuracy, 1)} en {num(r.cases)} documentos
      </p>
      <ul className="mt-1 text-muted">
        {Object.entries(r.layouts).map(([name, g]) => (
          <li key={name} className={r.worse.includes(name) ? "font-semibold text-bad" : ""}>
            {name}: {num(g.right)} de {num(g.fields)} datos (la activa, {num(r.active[name])})
          </li>
        ))}
      </ul>
      {!r.passed && (
        <p className="mt-1 font-medium text-bad">
          {[
            r.worse.length > 0 && "Lee peor que la versión activa",
            r.newly_invented.length > 0 && "Da valores que no están en el documento",
          ]
            .filter(Boolean)
            .join(". ")}
          . No se puede promocionar.
        </p>
      )}
      {failed.length > 0 && (
        <details className="mt-1">
          <summary className="cursor-pointer font-medium text-brand">Datos mal leídos</summary>
          <ul className="mt-1 space-y-1">
            {failed.map((x) => (
              <li key={x.id}>
                <span className="font-medium">{x.title}</span>
                {": "}
                {Object.entries(x.wrong)
                  .map(([name, w]) => `${name} (${STEP[w.step]})`)
                  .join(", ")}
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}

/** El estado inicial se copia al abrir: el refresco periódico no pisa lo que se escribe. */
function DraftForm({
  agentId,
  active,
  runtime,
  onDone,
}: {
  agentId: string;
  active: Version;
  runtime: Runtime;
  onDone: () => Promise<void>;
}) {
  const { call } = useSession();
  const { busy, run } = useAction();
  const [thresholds, setThresholds] = useState<Record<string, string>>(() =>
    Object.fromEntries(Object.entries(active.thresholds).map(([k, v]) => [k, String(v)])),
  );
  const [prompt, setPrompt] = useState(active.prompt_template);
  const [notes, setNotes] = useState("");
  const [provider, setProvider] = useState(active.provider);
  const [model, setModel] = useState(active.model);

  const save = () =>
    run(async () => {
      const draft = await call<Version>(`/governance/agents/${agentId}/drafts`, "POST", {
        thresholds: Object.fromEntries(Object.entries(thresholds).map(([k, v]) => [k, Number(v)])),
        prompt_template: prompt,
        notes,
        provider,
        model,
      });
      await onDone();
      return `Borrador ${draft.version} creado`;
    });

  return (
    <form
      className="space-y-3 border-t border-line p-4 text-sm"
      onSubmit={(e) => {
        e.preventDefault();
        save();
      }}
    >
      <div className="grid items-end gap-3 empty:hidden sm:grid-cols-2">
        {Object.entries(thresholds).map(([key, value]) => (
          <label key={key} className="block">
            <span className="text-muted">{THRESHOLD[key] ?? key}</span>
            <input
              type="number"
              step="any"
              min={0}
              required
              value={value}
              onChange={(e) => setThresholds((t) => ({ ...t, [key]: e.target.value }))}
              className={field}
            />
          </label>
        ))}
      </div>
      <label className="block">
        <span className="text-muted">Prompt</span>
        <textarea rows={7} required value={prompt} onChange={(e) => setPrompt(e.target.value)} className={field} />
      </label>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="block">
          <span className="text-muted">Proveedor</span>
          <select value={provider} onChange={(e) => setProvider(e.target.value)} className={field}>
            {Object.keys(PROVIDER)
              .filter((p) => p !== "mock" || runtime.playground)
              .map((p) => (
                <option key={p} value={p}>
                  {PROVIDER[p]}
                </option>
              ))}
          </select>
        </label>
        <label className="block">
          <span className="text-muted">Modelo exacto</span>
          <input
            required
            list={`${agentId}-modelos`}
            value={model}
            onChange={(e) => setModel(e.target.value)}
            className={field}
          />
          <datalist id={`${agentId}-modelos`}>
            {Object.keys(runtime.providers[provider]?.models ?? {}).map((m) => (
              <option key={m} value={m} />
            ))}
          </datalist>
        </label>
      </div>
      {agentId === "privacy-agent" && <WhoSees provider={provider} runtime={runtime} />}
      <label className="block">
        <span className="text-muted">Notas del cambio</span>
        <input value={notes} onChange={(e) => setNotes(e.target.value)} className={field} />
      </label>
      <Button type="submit" variant="primary" disabled={busy || !prompt.trim()}>
        Crear borrador
      </Button>
    </form>
  );
}

function Privacy() {
  const { user, call } = useSession();
  const { busy, run } = useAction();
  const name = useName();
  const { data, error, reload } = useApi<Customer[]>("/governance/customers", 5000);
  const [confirming, setConfirming] = useState<string | null>(null);
  const [proof, setProof] = useState<Proof | null>(null);

  const view = (id: string) =>
    run(async () => {
      setProof(null);
      setProof(await call<Proof>(`/governance/encryption/${id}`));
    });

  const shred = (c: Customer) =>
    run(async () => {
      setProof(null);
      const r = await call<{ destroyed_keys: string[] }>(`/governance/customers/${c.ref}/shred`, "POST");
      setConfirming(null);
      await reload();
      // Muestra la prueba con el primer expediente del cliente que tenga historial.
      for (const k of c.cases) {
        try {
          setProof(await call<Proof>(`/governance/encryption/${k.id}`));
          break;
        } catch {
          // Sin historial en Temporal: se prueba con el siguiente.
        }
      }
      return `Datos borrados. Claves destruidas: ${r.destroyed_keys.length}`;
    });

  return (
    <div className="space-y-4">
      <p className="text-sm text-muted">
        Cada cliente tiene sus propias claves de cifrado. Al destruirlas (crypto-shredding), sus datos guardados dejan de
        poder leerse para siempre, incluso en copias e historiales que no se pueden modificar.
      </p>
      {proof && (
        <Panel title={`Cifrado de ${proof.case_id}`} aside={<Button onClick={() => setProof(null)}>Cerrar</Button>}>
          <p className="border-b border-line px-4 py-2 text-xs break-all text-muted">
            Clave {proof.key_id} · Algoritmo {proof.cipher}
          </p>
          <div className="grid gap-4 p-4 text-sm md:grid-cols-2">
            <div className="min-w-0">
              <h3 className="mb-1 font-semibold">Lo que guarda Temporal</h3>
              <pre className="rounded-md bg-canvas p-3 text-xs break-all whitespace-pre-wrap">{proof.ciphertext}</pre>
            </div>
            <div className="min-w-0">
              <h3 className="mb-1 font-semibold">Lo que se puede leer con la clave</h3>
              {proof.readable && !proof.plaintext ? (
                <p role="status" className="rounded-md bg-canvas p-3">
                  Legible: la clave existe. Tu rol no puede ver los datos del cliente.
                </p>
              ) : proof.readable ? (
                <pre className="rounded-md bg-canvas p-3 text-xs break-all whitespace-pre-wrap">{proof.plaintext}</pre>
              ) : (
                <p role="status" className="rounded-md bg-bad-soft p-3 font-semibold text-bad">
                  Ilegible: la clave se destruyó
                </p>
              )}
            </div>
          </div>
        </Panel>
      )}
      <Panel title="Clientes">
        {error && <ErrorNote>{error}</ErrorNote>}
        {!data && !error && <Empty>Cargando…</Empty>}
        {data?.length === 0 && <Empty>Todavía no hay clientes.</Empty>}
        {!!data?.length && (
          <Table head={["Cliente", "Referencia", "Expedientes", "Estado", "Acción"]}>
            {data.map((c) => {
              const open = c.cases.some((k) => k.open);
              return (
                <tr key={c.ref}>
                  <Cell className="min-w-40 font-semibold">{c.display_name}</Cell>
                  <Cell className="whitespace-nowrap">{c.ref}</Cell>
                  <Cell>
                    <ul className="space-y-1">
                      {c.cases.map((k) => (
                        <li key={k.id} className="flex items-center gap-3 whitespace-nowrap">
                          {k.id}
                          {k.open && <Badge tone="warn">Abierto</Badge>}
                          <Button
                            variant="quiet"
                            disabled={busy}
                            aria-label={`Ver cifrado de ${k.id}`}
                            onClick={() => view(k.id)}
                          >
                            Ver cifrado
                          </Button>
                        </li>
                      ))}
                    </ul>
                  </Cell>
                  <Cell>
                    {c.shredded_at ? (
                      <>
                        <Badge tone="bad">Borrado</Badge>
                        <span className="mt-1 block text-xs text-muted">
                          El {longDate(c.shredded_at)} por {name(c.shredded_by)}
                        </span>
                      </>
                    ) : (
                      <Badge tone="ok">Activo</Badge>
                    )}
                  </Cell>
                  <Cell className="min-w-44">
                    {c.shredded_at || isReadOnly(user) ? null : confirming === c.ref && !open ? (
                      <div className="space-y-1.5">
                        <p className="text-xs text-bad">Esta acción no se puede deshacer.</p>
                        <div className="flex flex-wrap gap-2">
                          <Button variant="danger" disabled={busy} onClick={() => shred(c)}>
                            Confirmar borrado
                          </Button>
                          <Button disabled={busy} onClick={() => setConfirming(null)}>
                            Cancelar
                          </Button>
                        </div>
                      </div>
                    ) : (
                      <>
                        <Button disabled={busy || open} onClick={() => setConfirming(c.ref)}>
                          Borrar datos
                        </Button>
                        {open && (
                          <span className="mt-1 block text-xs text-muted">
                            Tiene expedientes abiertos. Ciérralos antes de borrar.
                          </span>
                        )}
                      </>
                    )}
                  </Cell>
                </tr>
              );
            })}
          </Table>
        )}
      </Panel>
    </div>
  );
}

const compact = (details: Record<string, unknown>) =>
  Object.entries(details)
    .map(([k, v]) => `${k}: ${v !== null && typeof v === "object" ? JSON.stringify(v) : show(v)}`)
    .join(" · ");

function Audit() {
  const audit = useApi<AuditRow[]>("/governance/audit", 5000);
  const worm = useApi<WormObject[]>("/governance/worm", 10000);
  const name = useName();

  return (
    <div className="space-y-4">
      <Panel title="Registro de auditoría">
        {audit.error && <ErrorNote>{audit.error}</ErrorNote>}
        {!audit.data && !audit.error && <Empty>Cargando…</Empty>}
        {audit.data?.length === 0 && <Empty>Todavía no hay eventos.</Empty>}
        {!!audit.data?.length && (
          <div className="max-h-[60vh] overflow-y-auto">
            <Table head={["Fecha", "Actor", "Evento", "Expediente", "Detalles"]}>
              {audit.data.map((e) => (
                <tr key={e.id}>
                  <Cell className="whitespace-nowrap">{when(e.at)}</Cell>
                  <Cell className="whitespace-nowrap">{name(e.actor)}</Cell>
                  <Cell className="min-w-40">{EVENT[e.event] ?? e.event}</Cell>
                  <Cell className="whitespace-nowrap">{e.case_id ?? "–"}</Cell>
                  <Cell className="min-w-64">
                    <span className="line-clamp-3 text-xs break-all text-muted" title={compact(e.details)}>
                      {compact(e.details) || "–"}
                    </span>
                  </Cell>
                </tr>
              ))}
            </Table>
          </div>
        )}
      </Panel>
      <Panel title="Archivo inmutable (WORM)">
        {worm.error && <ErrorNote>{worm.error}</ErrorNote>}
        {!worm.data && !worm.error && <Empty>Cargando…</Empty>}
        {worm.data?.length === 0 && <Empty>Todavía no hay expedientes archivados.</Empty>}
        {!!worm.data?.length && (
          <Table head={["Objeto", "Tamaño", "Modo de retención", "Retenido hasta"]}>
            {worm.data.map((o) => (
              <tr key={o.name}>
                <Cell className="min-w-64 text-xs break-all">{o.name}</Cell>
                <Cell className="whitespace-nowrap">
                  {(o.size / 1024).toLocaleString("es-ES", { maximumFractionDigits: 1 })} KB
                </Cell>
                <Cell>{o.mode ?? "Sin retención"}</Cell>
                <Cell className="whitespace-nowrap">{longDate(o.retain_until)}</Cell>
              </tr>
            ))}
          </Table>
        )}
      </Panel>
    </div>
  );
}

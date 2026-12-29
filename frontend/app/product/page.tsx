"use client";

import { useState } from "react";
import { Badge, Button, Cell, Empty, ErrorNote, PageTitle, Panel, RoleGate, Table, Tabs } from "@/components/ui";
import { Row } from "@/components/case";
import { isSenior, useMyLimit } from "@/components/team";
import type { Lob } from "@/lib/types";
import { ROUTE, eur, num, pct } from "@/lib/format";
import { useAction, useApi, useSession } from "@/lib/session";

interface Terms {
  activity_rates: { activity: string; rate: number }[];
  factors: Record<string, number>;
  coverages: string[];
  deductible: number;
}

interface Evaluation {
  compared_with: string;
  route_accuracy: number;
  unsafe_approvals: string[];
  passed: boolean;
  cases: {
    id: string;
    title: string;
    expected: string;
    before: string;
    after: string;
    ok: boolean;
    premium_before: number | null;
    premium_after: number | null;
  }[];
}

interface Version {
  lob: Lob;
  version: string;
  number: number;
  status: "draft" | "active" | "retired";
  terms: Terms;
  notes: string;
  created_by: string;
  created_at: string;
  evaluation: Evaluation | null;
  responsible: string | null;
  approved_by: string | null;
  approved_at: string | null;
}

interface Product {
  lob: Lob;
  label: string;
  factors: { key: string; label: string }[];
  coverages: string[];
  versions: Version[];
}

const VERSION_STATUS = {
  draft: ["Borrador", "idle"],
  active: ["Activa", "ok"],
  retired: ["Retirada", "idle"],
} as const;
const field = "mt-1 w-full min-w-0 rounded-md border border-line bg-surface px-2 py-1.5";

export default function Page() {
  return (
    <RoleGate roles={["senior_underwriter", "ai_governance"]}>
      <Products />
    </RoleGate>
  );
}

function Products() {
  const { user } = useSession();
  const [tab, setTab] = useState<Lob>("PROPERTY");
  const { data, error, reload } = useApi<Product[]>("/product");
  const product = data?.find((p) => p.lob === tab);
  const limit = useMyLimit(tab);
  const canEdit = isSenior(user) && limit > 0;

  return (
    <div className="min-w-0 space-y-4">
      <div>
        <PageTitle title="Producto" />
        <p className="text-sm text-muted">
          Cada póliza guarda la versión con la que se calculó. Promocionar otra no cambia las pólizas emitidas ni los
          expedientes abiertos.
        </p>
        {!canEdit && <p className="mt-1 text-sm text-warn">Solo suscripción sénior puede cambiar el producto, y solo en los ramos en los que tiene autorización.</p>}
      </div>
      <Tabs
        value={tab}
        onChange={setTab}
        options={[
          { id: "PROPERTY", label: "Property" },
          { id: "LIFE", label: "Life" },
        ]}
      />
      {error && <ErrorNote>{error}</ErrorNote>}
      {!data && !error && <Empty>Cargando…</Empty>}
      {product && <ProductView key={product.lob} product={product} canEdit={canEdit} reload={reload} />}
    </div>
  );
}

function ProductView({ product, canEdit, reload }: { product: Product; canEdit: boolean; reload: () => Promise<void> }) {
  const { users } = useSession();
  const [drafting, setDrafting] = useState(false);
  const active = product.versions.find((v) => v.status === "active");

  return (
    <>
      {active && (
        <Panel
          title={`${product.label}: versión activa ${active.version}`}
          aside={
            canEdit && (
              <Button aria-expanded={drafting} onClick={() => setDrafting(!drafting)}>
                {drafting ? "Descartar formulario" : "Nuevo borrador"}
              </Button>
            )
          }
        >
          <div className="grid gap-x-4 py-2 md:grid-cols-2">
            {active.terms.activity_rates.length > 0 && (
              <div className="min-w-0">
                <h3 className="px-4 py-1.5 text-sm font-semibold">Tasas por actividad (por mil)</h3>
                <dl>
                  {active.terms.activity_rates.map((a) => (
                    <Row key={a.activity} label={a.activity}>
                      {rate(a.rate)}
                    </Row>
                  ))}
                </dl>
              </div>
            )}
            <div className="min-w-0">
              <h3 className="px-4 py-1.5 text-sm font-semibold">Factores y condiciones</h3>
              <dl>
                {product.factors.map((f) => (
                  <Row key={f.key} label={f.label}>
                    {rate(active.terms.factors[f.key])}
                  </Row>
                ))}
                <Row label="Coberturas">{active.terms.coverages.join(", ") || "Ninguna"}</Row>
                <Row label="Franquicia">{eur(active.terms.deductible)}</Row>
                <Row label="Responsable de las reglas">
                  {users.find((u) => u.username === active.responsible)?.name ?? "Sin nombrar"}
                </Row>
              </dl>
            </div>
          </div>
          {drafting && canEdit && (
            <DraftForm
              product={product}
              active={active}
              onDone={async () => {
                setDrafting(false);
                await reload();
              }}
            />
          )}
        </Panel>
      )}
      <Versions product={product} active={active} canEdit={canEdit} reload={reload} />
    </>
  );
}

const rate = (v: number | undefined) =>
  v == null ? "–" : v.toLocaleString("es-ES", { maximumFractionDigits: 4, useGrouping: "always" });

/** El estado inicial se copia al abrir: el refresco periódico no pisa lo que se escribe. */
function DraftForm({ product, active, onDone }: { product: Product; active: Version; onDone: () => Promise<void> }) {
  const { call } = useSession();
  const { busy, run } = useAction();
  const [rows, setRows] = useState(() =>
    active.terms.activity_rates.map((a, id) => ({ id, activity: a.activity, rate: String(a.rate) })),
  );
  const [factors, setFactors] = useState<Record<string, string>>(() =>
    Object.fromEntries(Object.entries(active.terms.factors).map(([k, v]) => [k, String(v)])),
  );
  const [coverages, setCoverages] = useState(active.terms.coverages);
  const [deductible, setDeductible] = useState(String(active.terms.deductible));
  const [notes, setNotes] = useState("");

  const setRow = (id: number, change: Partial<(typeof rows)[number]>) =>
    setRows((r) => r.map((x) => (x.id === id ? { ...x, ...change } : x)));

  const save = () =>
    run(async () => {
      const draft = await call<Version>(`/product/${product.lob}/drafts`, "POST", {
        terms: {
          activity_rates: rows.map((r) => ({ activity: r.activity.trim(), rate: Number(r.rate) })),
          factors: Object.fromEntries(Object.entries(factors).map(([k, v]) => [k, Number(v)])),
          coverages: product.coverages.filter((c) => coverages.includes(c)),
          deductible: Number(deductible),
        },
        notes,
      });
      await onDone();
      return `Borrador ${draft.version} creado`;
    });

  return (
    <form
      className="space-y-4 border-t border-line p-4 text-sm"
      onSubmit={(e) => {
        e.preventDefault();
        save();
      }}
    >
      {product.lob === "PROPERTY" && (
        <fieldset className="space-y-2">
          <legend className="mb-1 font-semibold">Tasas por actividad (gana la primera que coincide)</legend>
          {rows.map((r, i) => (
            <div key={r.id} className="flex flex-wrap items-center gap-2">
              <input
                aria-label={`Actividad ${i + 1}`}
                required
                value={r.activity}
                onChange={(e) => setRow(r.id, { activity: e.target.value })}
                className="min-w-0 flex-1 rounded-md border border-line bg-surface px-2 py-1.5"
              />
              <input
                aria-label={`Tasa por mil ${i + 1}`}
                type="number"
                step="any"
                min={0}
                required
                value={r.rate}
                onChange={(e) => setRow(r.id, { rate: e.target.value })}
                className="w-24 rounded-md border border-line bg-surface px-2 py-1.5"
              />
              <Button onClick={() => setRows((x) => x.filter((y) => y.id !== r.id))}>Quitar</Button>
            </div>
          ))}
          <Button
            onClick={() =>
              setRows((x) => [...x, { id: Math.max(-1, ...x.map((y) => y.id)) + 1, activity: "", rate: "" }])
            }
          >
            Añadir actividad
          </Button>
        </fieldset>
      )}
      <div className="grid items-end gap-3 sm:grid-cols-2">
        {product.factors.map((f) => (
          <label key={f.key} className="block min-w-0">
            <span className="text-muted">{f.label}</span>
            <input
              type="number"
              step="any"
              min={0}
              required
              value={factors[f.key] ?? ""}
              onChange={(e) => setFactors((x) => ({ ...x, [f.key]: e.target.value }))}
              className={field}
            />
          </label>
        ))}
      </div>
      <fieldset>
        <legend className="mb-1 font-semibold">Coberturas</legend>
        <div className="flex flex-wrap gap-x-4 gap-y-1">
          {product.coverages.map((c) => (
            <label key={c} className="flex items-center gap-1.5">
              <input
                type="checkbox"
                checked={coverages.includes(c)}
                onChange={(e) => setCoverages((x) => (e.target.checked ? [...x, c] : x.filter((y) => y !== c)))}
              />
              {c}
            </label>
          ))}
        </div>
      </fieldset>
      <label className="block">
        <span className="text-muted">Franquicia (EUR)</span>
        <input
          type="number"
          step="any"
          min={0}
          required
          value={deductible}
          onChange={(e) => setDeductible(e.target.value)}
          className={field}
        />
      </label>
      <label className="block">
        <span className="text-muted">Notas del cambio</span>
        <input value={notes} onChange={(e) => setNotes(e.target.value)} className={field} />
      </label>
      <Button type="submit" variant="primary" disabled={busy}>
        Crear borrador
      </Button>
    </form>
  );
}

function changes(product: Product, from: Terms, to: Terms): string[] {
  const out: string[] = [];
  const before = new Map(from.activity_rates.map((a) => [a.activity, a.rate]));
  const after = new Map(to.activity_rates.map((a) => [a.activity, a.rate]));
  for (const [activity, value] of after) {
    const old = before.get(activity);
    if (old === undefined) out.push(`Actividad añadida: ${activity} (${rate(value)})`);
    else if (old !== value) out.push(`${activity}: ${rate(old)} → ${rate(value)}`);
  }
  for (const activity of before.keys()) if (!after.has(activity)) out.push(`Actividad quitada: ${activity}`);
  const order = (m: Map<string, number>, other: Map<string, number>) => [...m.keys()].filter((k) => other.has(k)).join();
  if (order(before, after) !== order(after, before)) out.push("Cambia el orden de las actividades");
  for (const f of product.factors)
    if (from.factors[f.key] !== to.factors[f.key])
      out.push(`${f.label}: ${rate(from.factors[f.key])} → ${rate(to.factors[f.key])}`);
  for (const c of to.coverages) if (!from.coverages.includes(c)) out.push(`Cobertura añadida: ${c}`);
  for (const c of from.coverages) if (!to.coverages.includes(c)) out.push(`Cobertura quitada: ${c}`);
  if (from.deductible !== to.deductible) out.push(`Franquicia: ${eur(from.deductible)} → ${eur(to.deductible)}`);
  return out;
}

function Versions({
  product,
  active,
  canEdit,
  reload,
}: {
  product: Product;
  active?: Version;
  canEdit: boolean;
  reload: () => Promise<void>;
}) {
  const { call, users } = useSession();
  const { busy, run } = useAction();
  const [picked, setPicked] = useState<string | null>(null);
  const name = (u: string) => users.find((x) => x.username === u)?.name ?? u;
  const shown =
    product.versions.find((v) => v.version === picked && v.evaluation) ?? product.versions.find((v) => v.evaluation);

  const act = (v: Version, action: "evaluate" | "promote") =>
    run(async () => {
      const row = await call<Version>(`/product/${product.lob}/versions/${v.version}/${action}`, "POST");
      setPicked(v.version);
      await reload();
      if (action === "promote") return `${v.version} promocionada`;
      return row.evaluation?.passed
        ? `${v.version} ha superado la evaluación`
        : `${v.version} no ha superado la evaluación`;
    });

  return (
    <>
      <Panel title="Versiones">
        <Table head={["Versión", "Estado", "Autor", "Cambios sobre la activa", "Evaluación", ...(canEdit ? ["Acciones"] : [])]}>
          {product.versions.map((v) => {
            const [label, tone] = VERSION_STATUS[v.status] ?? [v.status, "idle"];
            const e = v.evaluation;
            const diff = active ? changes(product, active.terms, v.terms) : [];
            const current = e?.compared_with === active?.version;
            return (
              <tr key={v.version}>
                <Cell>
                  <span className="font-semibold">{v.version}</span>
                  {v.notes && <span className="block min-w-24 text-xs text-muted">{v.notes}</span>}
                </Cell>
                <Cell>
                  <Badge tone={tone}>{label}</Badge>
                </Cell>
                <Cell className="whitespace-nowrap">{name(v.created_by)}</Cell>
                <Cell className="min-w-48 text-xs">
                  {diff.length === 0 ? (
                    <span className="text-muted">Sin cambios</span>
                  ) : (
                    <ul className="space-y-0.5">
                      {diff.map((d) => (
                        <li key={d}>{d}</li>
                      ))}
                    </ul>
                  )}
                </Cell>
                <Cell className="min-w-44">
                  {!e ? (
                    <span className="text-muted">Sin evaluar</span>
                  ) : (
                    <>
                      <Badge tone={e.passed ? "ok" : "bad"}>{e.passed ? "Superada" : "No superada"}</Badge>
                      {v.status === "draft" && !current && (
                        <span className="mt-1 block text-xs text-warn">
                          Evaluada contra {e.compared_with}, que ya no es la activa. Evalúala de nuevo.
                        </span>
                      )}
                      <Button
                        variant="quiet"
                        className="block"
                        aria-pressed={shown?.version === v.version}
                        aria-label={`Ver casos de ${v.version}`}
                        onClick={() => setPicked(v.version)}
                      >
                        Ver casos
                      </Button>
                    </>
                  )}
                </Cell>
                {canEdit && (
                  <Cell>
                    {v.status === "draft" && (
                      <div className="flex flex-col items-start gap-1.5 whitespace-nowrap">
                        <Button disabled={busy} onClick={() => act(v, "evaluate")}>
                          Evaluar
                        </Button>
                        {e?.passed && current && (
                          <Button variant="primary" disabled={busy} onClick={() => act(v, "promote")}>
                            Promocionar
                          </Button>
                        )}
                      </div>
                    )}
                  </Cell>
                )}
              </tr>
            );
          })}
        </Table>
      </Panel>
      {shown?.evaluation && <Cases version={shown.version} evaluation={shown.evaluation} />}
    </>
  );
}

function variation(before: number | null, after: number | null) {
  if (before == null || after == null || before === 0) return "–";
  const change = (after - before) / before;
  return `${change > 0 ? "+" : ""}${pct(change, 1)}`;
}

function Cases({ version, evaluation: e }: { version: string; evaluation: Evaluation }) {
  const premium = (v: number | null) => (v == null ? "Sin calcular" : eur(v));
  return (
    <Panel
      title={`Evaluación de ${version} frente a ${e.compared_with}`}
      aside={<Badge tone={e.passed ? "ok" : "bad"}>{e.passed ? "Superada" : "No superada"}</Badge>}
    >
      <p className="border-b border-line px-4 py-2 text-xs text-muted">
        Decisiones correctas {pct(e.route_accuracy, 1)}, aprobaciones indebidas {num(e.unsafe_approvals.length)}
      </p>
      <Table head={["Caso", "Prima antes", "Prima después", "Variación", "Decisión"]}>
        {e.cases.map((c) => (
          <tr key={c.id} className={c.ok ? "" : "bg-bad-soft text-bad"}>
            <Cell className="min-w-40">{c.title}</Cell>
            <Cell className="whitespace-nowrap">{premium(c.premium_before)}</Cell>
            <Cell className="whitespace-nowrap">{premium(c.premium_after)}</Cell>
            <Cell className="whitespace-nowrap">{variation(c.premium_before, c.premium_after)}</Cell>
            <Cell className="min-w-40">
              {c.before !== c.after && `${ROUTE[c.before] ?? c.before} → `}
              {ROUTE[c.after] ?? c.after}
              {!c.ok && <span className="block text-xs">Se esperaba {ROUTE[c.expected] ?? c.expected}</span>}
            </Cell>
          </tr>
        ))}
      </Table>
    </Panel>
  );
}

"use client";

import { KIND, ROUTE, eur, num, pct } from "@/lib/format";
import { ExamLine } from "../learning/exam";
import { Badge, Cell, Panel, Table } from "../ui";
import { DECISION, HINT_LABEL, premiumText, type Evaluation, type HintsReport, type SectionInfo } from "./model";

const route = (r: string) => ROUTE[r] ?? r;
const signed = (v: number) => `${v > 0 ? "+" : ""}${eur(v)}`;
const change = (before: string, after: string) => (before === after ? route(after) : `Antes ${route(before).toLowerCase()}, ahora ${route(after).toLowerCase()}`);

export function EvaluationPanel({ version, evaluation: e, sections }: { version: string; evaluation: Evaluation; sections: SectionInfo[] }) {
  const failed = e.own.filter((c) => !c.ok);
  const label = (key: string) => sections.find((s) => s.key === key)?.label ?? key;
  return (
    <Panel
      title={`Evaluación de ${version} frente a ${e.compared_with}`}
      aside={<Badge tone={e.passed ? "ok" : "bad"}>{e.passed ? "Superada" : "No superada"}</Badge>}
    >
      <div className="space-y-1 px-4 py-3 text-sm">
        <p>
          Casos propios: {num(e.own.length - failed.length)} de {num(e.own.length)} coinciden. Documentos: {pct(e.route_accuracy, 1)} de decisiones
          correctas, {num(e.unsafe_approvals.length)} aprobaciones indebidas.
        </p>
        {e.untried.length > 0 && <p className="text-bad">Falta probar: {e.untried.join("; ")}.</p>}
        {e.tools?.map((t) => (
          <p key={t.tool} className={t.ok ? "" : "rounded-md bg-bad-soft px-3 py-1.5 text-bad"}>
            {t.ok
              ? `El servicio de ${t.label} contesta bien a sus ${num(t.checks.length)} comprobaciones.`
              : `El servicio de ${t.label} no contesta bien. ${t.checks.flatMap((c) => (c.problem ? [`${c.check}: ${c.problem}`] : [])).join(". ")}.`}
          </p>
        ))}
        {failed.map((c) => (
          <p key={`${c.section}-${c.id}`} className="rounded-md bg-bad-soft px-3 py-1.5 text-bad">
            <span className="font-semibold">
              {label(c.section)}: {c.title}.
            </span>{" "}
            Se esperaba {DECISION[c.expected]}
            {c.premium_expected != null && ` con ${eur(c.premium_expected)}`} y se obtiene {DECISION[c.got]}
            {c.premium != null && ` con ${eur(c.premium)}`}.
          </p>
        ))}
      </div>
      {e.learning && (
        <div className="border-t border-line px-4 py-3 text-sm">
          <ExamLine exam={e.learning} />
        </div>
      )}
      {e.reading && <HintsResult report={e.reading} />}
      <h3 className="border-t border-line px-4 py-2 text-sm font-semibold">Documentos de prueba</h3>
      <Table head={["Documento", "Antes", "Después", "Esperado", "Prima antes", "Prima después"]}>
        {e.documents.map((d) => (
          <tr key={d.id} className={d.ok ? "" : "bg-bad-soft text-bad"}>
            <Cell className="min-w-48">{d.title}</Cell>
            <Cell className="whitespace-nowrap">{route(d.before)}</Cell>
            <Cell className={`whitespace-nowrap ${d.before !== d.after ? "font-semibold" : ""}`}>{route(d.after)}</Cell>
            <Cell className="whitespace-nowrap">{route(d.expected)}</Cell>
            <Cell className="whitespace-nowrap">{premiumText(d.premium_before)}</Cell>
            <Cell className="whitespace-nowrap">{premiumText(d.premium_after)}</Cell>
          </tr>
        ))}
      </Table>
      <div className="border-t border-line px-4 py-3 text-sm">
        <h3 className="font-semibold">Qué expedientes cambiarían</h3>
        <p className="text-muted">
          Se recalcula con lo que se leyó entonces. Los Suplementos no se incluyen y ningún expediente se modifica.
          {e.impact.skipped > 0 && ` Sin datos para recalcular: ${num(e.impact.skipped)}.`}
        </p>
        {e.impact.kinds.length === 0 && <p className="mt-1">No hay expedientes que recalcular.</p>}
        <ul className="mt-1">
          {e.impact.kinds.map((k) => (
            <li key={k.kind}>
              {KIND[k.kind] ?? k.kind}: cambian {num(k.changed)} de {num(k.seen)}
              {(k.premium_before > 0 || k.premium_after > 0) &&
                `. Diferencia de prima total ${signed(Math.round((k.premium_after - k.premium_before) * 100) / 100)}`}
            </li>
          ))}
        </ul>
      </div>
      {e.impact.changed.length > 0 && (
        <Table head={["Expediente", "Decisión", "Prima antes", "Prima después"]}>
          {e.impact.changed.map((c) => (
            <tr key={c.id}>
              <Cell className="whitespace-nowrap">
                {c.id} {c.open && <Badge tone="warn">Abierto</Badge>}
              </Cell>
              <Cell className="min-w-48">{change(c.before, c.after)}</Cell>
              <Cell className="whitespace-nowrap">{premiumText(c.premium_before)}</Cell>
              <Cell className="whitespace-nowrap">{premiumText(c.premium_after)}</Cell>
            </tr>
          ))}
        </Table>
      )}
    </Panel>
  );
}

/** Con las indicaciones nuevas y sin ellas, en los mismos documentos. */
function HintsResult({ report: r }: { report: HintsReport }) {
  return (
    <div className="space-y-2 border-t border-line px-4 py-3 text-sm">
      <h3 className="flex flex-wrap items-center gap-2 font-semibold">
        Indicaciones de lectura
        <Badge tone={r.passed ? "ok" : "bad"}>{r.passed ? "No lee peor" : "No superada"}</Badge>
      </h3>
      <p>
        {num(r.cases)} documentos de lectura y {num(r.decision_cases)} de decisión, leídos con las indicaciones nuevas y con las que rigen.
      </p>
      <ul>
        {Object.entries(r.layouts).map(([name, g]) => (
          <li key={name} className={r.worse.includes(name) ? "font-semibold text-bad" : ""}>
            {name}: {num(g.right)} de {num(g.fields)} datos{r.active[name] !== g.right && `, antes ${num(r.active[name])}`}
          </li>
        ))}
      </ul>
      {r.newly_invented.length > 0 && <p className="text-bad">Da valores que no están: {r.newly_invented.join(", ")}.</p>}
      {r.regressions.map((x) => (
        <p key={`${x.case}-${x.field}`} className="text-bad">
          {x.title}: {x.field === "needless" ? "pediría al bróker algo que ya está" : `lee mal «${x.field}»`}.
        </p>
      ))}
      {r.fields.map((f) => (
        <div key={`${f.section}-${f.field}`}>
          <p>
            <span className="font-semibold">{f.label}.</span> Lo traen {num(f.cases)} documentos leídos con IA.
          </p>
          {f.unmeasured && <p className="text-bad">Ningún caso lo prueba: así no se puede aprobar.</p>}
          {f.untested.length > 0 && (
            <p className="text-warn">
              Sin medir: {f.untested.map((k) => HINT_LABEL[k].toLowerCase()).join(", ")}. El lector simulado no lo lee, hace falta un modelo real.
            </p>
          )}
        </div>
      ))}
    </div>
  );
}

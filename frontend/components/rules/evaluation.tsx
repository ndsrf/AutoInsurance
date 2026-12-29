"use client";

import { KIND, ROUTE, eur, num, pct } from "@/lib/format";
import { Badge, Cell, Panel, Table } from "../ui";
import { DECISION, premiumText, type Evaluation, type SectionInfo } from "./model";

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
        {e.untried.length > 0 && <p className="text-bad">Sin ningún caso de prueba: {e.untried.join(", ")}.</p>}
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

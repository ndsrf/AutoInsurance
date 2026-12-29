"use client";

import { eur } from "@/lib/format";
import { Cell, Empty, Panel, Table } from "../ui";
import {
  DECISION,
  MISSING,
  REJECTION,
  TYPE_LABEL,
  conditionText,
  decimal,
  factsOf,
  hintsText,
  premiumText,
  ruleText,
  termLabel,
  termText,
  type Catalogue,
  type Fact,
  type RuleLine,
  type Section,
  type SectionInfo,
  type Step,
} from "./model";

function stepText(s: Step, facts: Fact[]): string {
  if (s.fijo !== null) return `Multiplica siempre por ${decimal(s.fijo)}`;
  const dato = facts.find((f) => f.name === (s.tasa_por_mil ?? s.factor));
  const label = dato?.label ?? s.tasa_por_mil ?? s.factor;
  const head = s.tasa_por_mil ? `Tasa por mil según ${label}` : `Factor según ${label}`;
  const parts: string[] = [];
  if (s.valores) parts.push(s.valores.map((v) => `${v.es} ${decimal(v.vale)}`).join(" · "));
  if (s.tramos) parts.push(s.tramos.map((b) => `menor que ${decimal(b.menor_que)}: ${decimal(b.vale)}`).join(" · "));
  if (s.por_cada_uno !== null) parts.push(`suma ${decimal(s.por_cada_uno)} por cada uno`);
  if (!s.valores && !s.tramos && s.por_cada_uno === null) parts.push("la tasa es el propio dato");
  if (s.resto !== null) parts.push(`resto ${decimal(s.resto)}`);
  if (s.si_no_consta !== null) parts.push(`si no consta ${decimal(s.si_no_consta)}, y lo mira una persona`);
  return `${head}: ${parts.join(". ")}`;
}

export function SectionView({
  section,
  info,
  line,
  lookups,
}: {
  section: Section;
  info: SectionInfo;
  /** Solo en la sección de contratación de un Ramo. */
  line?: RuleLine;
  lookups: Catalogue["new_line"]["lookups"];
}) {
  const facts = factsOf(info, section);
  const price = section.prima;
  const named = (n: string) => (n === "nif" ? "NIF" : (facts.find((f) => f.name === n)?.label ?? n).toLowerCase());
  return (
    <div className="space-y-4">
      {line && (
        <Panel title="Ficha del ramo">
          <dl className="divide-y divide-line text-sm">
            {[
              ["Qué cubre", line.descripcion],
              ["Títulos con los que se reconoce", line.titulos.join(", ") || "–"],
              ["Palabras con las que se reconoce", line.palabras.join(", ") || "–"],
              [
                "Qué se consulta fuera",
                line.consultas
                  .map((u) => `${lookups.find((l) => l.id === u.consulta)?.label ?? u.consulta}, con ${[u.con].flat().map(named).join(" y ")}`)
                  .join("; ") || "Nada",
              ],
              [
                "Actividad que se investiga si la tarifa no la reconoce",
                line.investigacion ? [line.investigacion.actividad, line.investigacion.direccion].flatMap((n) => (n ? [named(n)] : [])).join(", con ") : "Ninguna",
              ],
              ["Importe asegurado", [line.suma.etiqueta, ...hintsText(line.suma)].join(". ")],
              ["Un rechazo", REJECTION[line.rechazo].toLowerCase()],
              ["Reglas de sus siniestros", line.siniestros ? "Propias" : "Las comunes de la compañía"],
            ].map(([label, value]) => (
              <div key={label} className="flex flex-wrap justify-between gap-x-4 px-4 py-2">
                <dt className="text-muted">{label}</dt>
                <dd className="font-medium break-words">{value}</dd>
              </div>
            ))}
          </dl>
        </Panel>
      )}
      <Panel title="Criterios">
        {section.criterios.length === 0 ? (
          <Empty>No hay criterios. Solo actúan los límites de las condiciones.</Empty>
        ) : (
          <ol className="divide-y divide-line text-sm">
            {section.criterios.map((r) => (
              <li key={r.id} className="px-4 py-2.5 break-words">
                <p className="font-medium">{ruleText(r, facts)}</p>
                <p className="text-muted">Motivo: {r.motivo}</p>
              </li>
            ))}
          </ol>
        )}
      </Panel>
      {price && (
        <Panel title="Prima, paso a paso">
          <p className="border-b border-line px-4 py-2 text-sm text-muted">
            Prima = {(facts.find((f) => f.name === price.base)?.label ?? price.base).toLowerCase()} × todos los pasos. Mínimo{" "}
            {eur(price.prima_minima)}. Cada cobertura añadida por un Suplemento recarga {decimal((price.recargo_por_cobertura ?? 0) * 100)} %.
            Perfil medio desde {decimal(price.perfil.medio_desde)} y alto desde {decimal(price.perfil.alto_desde)}.
          </p>
          <ol className="divide-y divide-line text-sm">
            {price.pasos.map((s, i) => (
              <li key={s.nombre} className="px-4 py-2.5 break-words">
                <p className="font-semibold">
                  {i + 1}. {s.nombre}
                </p>
                <p>{stepText(s, facts)}</p>
              </li>
            ))}
          </ol>
        </Panel>
      )}
      <Panel title="Condiciones">
        <dl className="divide-y divide-line text-sm">
          {Object.entries(section.condiciones).map(([key, value]) => (
            <div key={key} className="flex flex-wrap justify-between gap-x-4 px-4 py-2">
              <dt className="text-muted">{termLabel(info.key, key, line)}</dt>
              <dd className="font-medium break-words">
                {termText(value)}
              </dd>
            </div>
          ))}
        </dl>
      </Panel>
      {info.base && (
        <Panel title="Campos propios">
          {!section.campos?.length ? (
            <Empty>Esta compañía no pide ningún dato propio en esta sección.</Empty>
          ) : (
            <ul className="divide-y divide-line text-sm">
              {section.campos.map((f) => (
                <li key={f.id} className="px-4 py-2.5 break-words">
                  <p className="font-semibold">{f.etiqueta}</p>
                  <p>
                    {TYPE_LABEL[f.tipo]}
                    {f.valores.length > 0 && `: ${f.valores.join(", ")}`}. Si falta: {MISSING[f.si_falta].toLowerCase()}.
                    {f.solo_si.length > 0 && ` Solo si ${f.solo_si.map((c) => conditionText(c, facts)).join(" y ")}.`}
                  </p>
                  {f.agrupa && (
                    <p>
                      {f.agrupa.grupos
                        .map((g) => `«${g.es}» si dice ${g.si_dice.join(" o ")}${g.salvo.length ? `, salvo ${g.salvo.join(" o ")}` : ""}`)
                        .join("; ")}
                      ; si no, «{f.agrupa.resto}».
                    </p>
                  )}
                  {f.pregunta && <p className="text-muted">Pregunta al bróker: {f.pregunta}</p>}
                  {hintsText(f).map((x) => (
                    <p key={x} className="text-muted">
                      {x}
                    </p>
                  ))}
                </li>
              ))}
            </ul>
          )}
        </Panel>
      )}
      {!!line?.calculados.length && (
        <Panel title="Datos calculados">
          <ul className="divide-y divide-line text-sm">
            {line.calculados.map((d) => (
              <li key={d.id} className="px-4 py-2.5 break-words">
                <p className="font-semibold">{d.etiqueta}</p>
                <p>
                  {d.diferencia
                    ? `Diferencia entre ${d.diferencia.map(named).join(" y ")}.`
                    : `Sí, si «${named(d.declara ?? "")}» dice algo${d.salvo.length ? ` que no sea ${d.salvo.join(" ni ")}` : ""}.`}
                </p>
              </li>
            ))}
          </ul>
        </Panel>
      )}
      <Panel title="Casos de prueba">
        {section.pruebas.casos.length === 0 ? (
          <Empty>No hay casos: sin ellos un borrador no supera la evaluación.</Empty>
        ) : (
          <Table head={["Caso", "Decisión esperada", ...(info.base ? ["Prima esperada"] : [])]}>
            {section.pruebas.casos.map((c) => (
              <tr key={c.id}>
                <Cell className="min-w-48">{c.titulo}</Cell>
                <Cell>{DECISION[c.esperado.decision]}</Cell>
                {info.base && <Cell className="whitespace-nowrap">{premiumText(c.esperado.prima)}</Cell>}
              </tr>
            ))}
          </Table>
        )}
        {Object.keys(section.pruebas.documentos).length > 0 && (
          <p className="border-t border-line px-4 py-2 text-sm">
            <span className="text-muted">Documentos del Golden Dataset con otra decisión: </span>
            {Object.entries(section.pruebas.documentos)
              .map(([id, d]) => `${id} ${DECISION[d].toLowerCase()}`)
              .join(", ")}
          </p>
        )}
      </Panel>
    </div>
  );
}

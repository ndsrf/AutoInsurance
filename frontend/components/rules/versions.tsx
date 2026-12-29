"use client";

import { useState } from "react";
import { when } from "@/lib/format";
import { useAction, useApi, useSession } from "@/lib/session";
import { Badge, Button, Cell, Empty, ErrorNote, Panel, Table } from "../ui";
import type { Source } from "./editor";
import { EvaluationPanel } from "./evaluation";
import { Importer } from "./importer";
import { INPUT, Labelled } from "./inputs";
import {
  APPROVER_LABEL,
  STATUS_LABEL,
  canEditRules,
  decimal,
  originText,
  type Catalogue,
  type FullVersion,
  type SectionKey,
  type Version,
} from "./model";

export function VersionsTab({
  catalogue,
  selected,
  onSelect,
  reload,
  onEdit,
}: {
  catalogue: Catalogue;
  selected: string | null;
  onSelect: (v: string) => void;
  reload: () => Promise<void>;
  onEdit: (source: Source) => void;
}) {
  const { user, users } = useSession();
  const editor = canEditRules(user);
  const { versions, sections } = catalogue;
  const name = (u: string) => users.find((x) => x.username === u)?.name ?? (u === "seed" ? "Sistema" : u);
  const labels = (keys?: SectionKey[]) => (keys ?? []).map((k) => sections.find((s) => s.key === k)?.label ?? k).join(", ");
  const shown =
    selected ?? versions.find((v) => v.status === "draft" || v.status === "scheduled")?.version ?? catalogue.active;
  const picked = versions.find((v) => v.version === shown);

  return (
    <div className="space-y-4">
      <Panel title="Versiones">
        <Table head={["Versión", "Estado", "Autor", "Origen y notas", "Expedientes abiertos", "Cambia", "Falta por aprobar"]}>
          {versions.map((v) => {
            const [label, tone] = STATUS_LABEL[v.status];
            return (
              <tr key={v.version} className={v.version === shown ? "bg-brand-soft/50" : ""}>
                <Cell>
                  <Button variant="quiet" aria-label={`Ver ${v.version}`} aria-pressed={v.version === shown} onClick={() => onSelect(v.version)}>
                    {v.version}
                  </Button>
                </Cell>
                <Cell>
                  <Badge tone={tone}>{label}</Badge>
                  {v.status === "scheduled" && <span className="block text-xs whitespace-nowrap text-muted">{when(v.effective_at)}</span>}
                </Cell>
                <Cell className="whitespace-nowrap">{name(v.created_by)}</Cell>
                <Cell className="min-w-44">
                  {originText(v.origin)}
                  {v.notes && <span className="block text-xs text-muted">{v.notes}</span>}
                </Cell>
                <Cell>{v.open_cases ?? 0}</Cell>
                <Cell className="min-w-28">{labels(v.changed) || "–"}</Cell>
                <Cell className="min-w-44">
                  {v.needs?.length
                    ? v.needs.map((k) => {
                        const s = sections.find((x) => x.key === k)!;
                        return (
                          <span key={k} className="block text-xs">
                            {s.label}: {APPROVER_LABEL[s.approver]}
                          </span>
                        );
                      })
                    : "–"}
                </Cell>
              </tr>
            );
          })}
        </Table>
      </Panel>
      {picked && (
        <Detail
          key={picked.version}
          summary={picked}
          catalogue={catalogue}
          reload={reload}
          onSelect={onSelect}
          onEdit={onEdit}
        />
      )}
      {editor && (
        <>
          <Importer onImported={async (v) => { await reload(); onSelect(v); }} />
          <MoveCase />
        </>
      )}
    </div>
  );
}

function Detail({
  summary,
  catalogue,
  reload,
  onSelect,
  onEdit,
}: {
  summary: Version;
  catalogue: Catalogue;
  reload: () => Promise<void>;
  onSelect: (v: string) => void;
  onEdit: (source: Source) => void;
}) {
  const { user, call, token } = useSession();
  const { busy, run } = useAction();
  const version = summary.version;
  const full = useApi<FullVersion>(`/rules/versions/${version}`, 5000);
  const [other, setOther] = useState<string | null>(null);
  const [date, setDate] = useState("");
  const [reason, setReason] = useState("");
  const [notes, setNotes] = useState("");
  // La que rige se compara con la anterior.
  const fallback =
    version === catalogue.active ? (catalogue.versions.find((v) => v.status === "retired")?.version ?? null) : catalogue.active;
  const against = other ?? fallback;
  const compare = useApi<{ differences: { section: SectionKey; path: string; before: string | null; after: string | null }[] }>(
    against && against !== version ? `/rules/compare?a=${against}&b=${version}` : null,
    10000,
  );
  // Una lista vacía en un elemento nuevo o quitado no cuenta nada.
  const differences = compare.data?.differences.filter((d) => (d.before ?? "") !== (d.after ?? ""));
  const v = full.data;
  if (full.error) return <ErrorNote>{full.error}</ErrorNote>;
  if (!v) return <Panel><Empty>Cargando…</Empty></Panel>;

  const editor = canEditRules(user);
  const label = (k: SectionKey) => catalogue.sections.find((s) => s.key === k)?.label ?? k;
  const author = [v.created_by, ...(v.origin.editors ?? [])].includes(user.username);
  const needs = v.needs ?? [];
  const hasRole = needs.some((k) => user.roles.includes(catalogue.sections.find((s) => s.key === k)!.approver));
  const blocked =
    v.blocker ??
    (author
      ? "4 ojos: aprueba una persona distinta de quien escribió el borrador."
      : !hasRole
        ? `Las secciones que faltan las aprueba otro rol: ${needs.map((k) => `${label(k)}, ${APPROVER_LABEL[catalogue.sections.find((s) => s.key === k)!.approver]}`).join("; ")}.`
        : null);

  const act = (action: () => Promise<string>) =>
    run(async () => {
      const text = await action();
      await Promise.all([full.reload(), reload()]);
      return text;
    });

  const evaluate = () =>
    act(async () => {
      const r = await call<FullVersion>(`/rules/versions/${version}/evaluate`, "POST");
      return r.evaluation?.passed ? `${version} ha superado la evaluación` : `${version} no ha superado la evaluación`;
    });
  const approve = () =>
    act(async () => {
      const r = await call<FullVersion>(`/rules/versions/${version}/approve`, "POST", {
        effective_at: date ? new Date(date).toISOString() : null,
      });
      setDate("");
      if (r.status === "active") return `${version} aprobada y en vigor`;
      if (r.status === "scheduled") return `${version} programada para el ${when(r.effective_at)}`;
      return `Aprobación registrada. Falta: ${(r.needs ?? []).map(label).join(", ")}`;
    });
  const cancel = () =>
    act(async () => {
      await call(`/rules/versions/${version}/cancel`, "POST", { reason });
      setReason("");
      return `Programación de ${version} cancelada`;
    });
  const restore = () =>
    run(async () => {
      const r = await call<FullVersion>(`/rules/versions/${version}/restore`, "POST", { notes });
      await reload();
      onSelect(r.version);
      return `Borrador ${r.version} creado con el contenido de ${version}. Evalúalo y que lo apruebe otra persona`;
    });
  const download = () =>
    run(async () => {
      const r = await fetch(`/api/rules/versions/${version}/export`, { headers: { authorization: `Bearer ${token}` } });
      if (!r.ok) throw new Error(`No se ha podido descargar (error ${r.status})`);
      const url = URL.createObjectURL(await r.blob());
      const a = document.createElement("a");
      a.href = url;
      a.download = `${catalogue.company.id}-${version}.zip`;
      a.click();
      URL.revokeObjectURL(url);
    });

  const [status, tone] = STATUS_LABEL[v.status];
  return (
    <>
      <Panel
        title={
          <span className="flex flex-wrap items-center gap-2">
            Versión {version} <Badge tone={tone}>{status}</Badge>
          </span>
        }
        aside={
          <Button disabled={busy} onClick={download}>
            Descargar
          </Button>
        }
      >
        <div className="space-y-3 p-4 text-sm">
          {v.approvals.map((a) => (
            <p key={a.sub} className="rounded-md bg-ok-soft px-3 py-1.5 text-ok">
              Aprobado por {a.name}, {when(a.at)}: {a.sections.map(label).join(", ")}
              {a.effective_at && `. Para el ${when(a.effective_at)}`}
            </p>
          ))}
          {v.status === "draft" && editor && (
            <>
              <div className="flex flex-wrap gap-2">
                <Button onClick={() => onEdit({ content: v.content, draft: version, from: version, notes: v.notes, section: v.changed?.[0] ?? "property" })}>
                  Editar
                </Button>
                <Button disabled={busy} onClick={evaluate}>
                  Evaluar
                </Button>
              </div>
              {blocked ? (
                <p className="rounded-md bg-warn-soft px-3 py-1.5 text-warn">No puedes aprobarla todavía. {blocked}</p>
              ) : (
                <div className="flex flex-wrap items-end gap-2">
                  <Labelled label="Entra en vigor el (vacío: al aprobar)">
                    <input type="datetime-local" value={date} onChange={(e) => setDate(e.target.value)} className={INPUT} />
                  </Labelled>
                  <Button variant="primary" disabled={busy} onClick={approve}>
                    Aprobar
                  </Button>
                </div>
              )}
            </>
          )}
          {v.status === "scheduled" && (
            <>
              <p>Entrará en vigor el {when(v.effective_at)}.</p>
              {editor && (
                <div className="flex flex-wrap items-end gap-2">
                  <Labelled label="Motivo de la cancelación" className="flex-1 basis-56">
                    <input value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} className={INPUT} />
                  </Labelled>
                  <Button variant="danger" disabled={busy || !reason.trim()} onClick={cancel}>
                    Cancelar programación
                  </Button>
                </div>
              )}
            </>
          )}
          {editor && (v.status === "retired" || v.status === "scheduled") && (
            <div className="flex flex-wrap items-end gap-2">
              <Labelled label="Notas para volver a esta versión" className="flex-1 basis-56">
                <input value={notes} maxLength={500} onChange={(e) => setNotes(e.target.value)} className={INPUT} />
              </Labelled>
              <Button disabled={busy || !notes.trim()} onClick={restore}>
                Volver a esta versión
              </Button>
            </div>
          )}
          {v.status === "active" && <p className="text-muted">Es la que rige. Para cambiarla, entra en la pestaña Reglas.</p>}
          <Labelled label="Comparar con" className="max-w-xs">
            <select value={against ?? ""} onChange={(e) => setOther(e.target.value)} className={INPUT}>
              {!against && <option value="">No hay otra versión</option>}
              {catalogue.versions
                .filter((x) => x.version !== version)
                .map((x) => (
                  <option key={x.version} value={x.version}>
                    {x.version} ({STATUS_LABEL[x.status][0].toLowerCase()})
                  </option>
                ))}
            </select>
          </Labelled>
        </div>
        {compare.error && <ErrorNote>{compare.error}</ErrorNote>}
        {differences &&
          (differences.length === 0 ? (
            <p className="border-t border-line px-4 py-3 text-sm text-muted">No hay diferencias con {against}.</p>
          ) : (
            <Table head={["Sección", "Qué", `En ${against}`, `En ${version}`]}>
              {differences.map((d) => (
                <tr key={`${d.section} ${d.path}`}>
                  <Cell className="whitespace-nowrap">{label(d.section)}</Cell>
                  <Cell className="min-w-44">{pathText(d.path)}</Cell>
                  <Cell className="min-w-24 break-words">{d.before === null ? "No estaba" : shownValue(d.before)}</Cell>
                  <Cell className="min-w-24 font-semibold break-words">{d.after === null ? "Se quita" : shownValue(d.after)}</Cell>
                </tr>
              ))}
            </Table>
          ))}
      </Panel>
      {v.evaluation ? (
        <EvaluationPanel version={version} evaluation={v.evaluation} sections={catalogue.sections} />
      ) : (
        v.status === "draft" && <Panel><Empty>Sin evaluar. Evalúa el borrador antes de aprobarlo.</Empty></Panel>
      )}
    </>
  );
}

const PART: Record<string, string> = {
  criterios: "Criterios",
  condiciones: "Condiciones",
  prima: "Prima",
  pasos: "Pasos",
  pruebas: "Casos",
  casos: "",
  campos: "Campos propios",
  valores: "Valores",
  tramos: "Tramos",
  motivo: "motivo",
  entonces: "resultado",
  si: "condiciones",
  si_alguna: "al menos una",
  solo_si: "solo si",
  si_falta: "si falta",
  si_no_consta: "si no consta",
  esperado: "esperado",
  prima_minima: "Prima mínima",
  automatico_hasta: "Automático hasta",
  franquicia: "Franquicia",
  coberturas: "Coberturas",
};
const shownValue = (v: string) => (/^-?\d+(\.\d+)?$/.test(v) ? decimal(Number(v)) : v);
const pathText = (path: string) =>
  path
    .split(" › ")
    .map((p) => PART[p] ?? p.replaceAll("_", " "))
    .filter(Boolean)
    .join(" · ");

function MoveCase() {
  const { call } = useSession();
  const { busy, run } = useAction();
  const [id, setId] = useState("");
  const [reason, setReason] = useState("");
  return (
    <Panel title="Pasar un expediente abierto a las reglas en vigor">
      <form
        className="space-y-3 p-4 text-sm"
        onSubmit={(e) => {
          e.preventDefault();
          run(async () => {
            const r = await call<{ id: string; rules_version: string }>(`/cases/${encodeURIComponent(id.trim())}/rules`, "POST", { reason });
            setId("");
            setReason("");
            return `${r.id} usa ahora las reglas ${r.rules_version}`;
          });
        }}
      >
        <p className="text-muted">El expediente se recalcula y las firmas que tuviera dejan de valer.</p>
        <div className="flex flex-wrap items-end gap-2">
          <Labelled label="Número de expediente">
            <input required value={id} onChange={(e) => setId(e.target.value)} className={INPUT} />
          </Labelled>
          <Labelled label="Motivo del cambio de reglas" className="flex-1 basis-56">
            <input required maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} className={INPUT} />
          </Labelled>
          <Button type="submit" disabled={busy || !id.trim() || !reason.trim()}>
            Cambiar sus reglas
          </Button>
        </div>
      </form>
    </Panel>
  );
}

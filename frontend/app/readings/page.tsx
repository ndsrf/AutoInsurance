"use client";

import { useState } from "react";
import { CaseHeader, Confidence, display, DocumentViewer, readBy, SortedBy, useFocus, type Focus } from "@/components/case";
import { Badge, Button, Cell, Empty, ErrorNote, PageTitle, Panel, StatusBadge, Table, Tabs } from "@/components/ui";
import { FORMAT, KIND, num, pct, show, when } from "@/lib/format";
import { isReadOnly, useAction, useApi, useSession } from "@/lib/session";
import type { CaseDetail, Evidence, Kind, Reading, Sorting, StepUse } from "@/lib/types";

interface Row {
  id: string;
  kind: Kind;
  broker_id: string;
  title: string;
  filename: string;
  status: string;
  created_at: string;
  reading: Reading;
  doubts: string[];
  corrected: string[];
  review: { wrong: string[]; fields: number; reviewer: string; at: string } | null;
}

interface Group {
  broker_id: string;
  kind: Kind;
  format: Reading["format"];
  total: number;
  reviewed: number;
  accuracy: number | null;
  worst: string[];
  differences: string[];
}

interface Preview {
  kind: Kind;
  sorting: Sorting | null;
  needs_person: string | null;
  extraction: { fields: Record<string, Evidence>; reading: Reading; summary: string; model: string; steps?: StepUse[] };
}

type Filter = "pending" | "reviewed" | "all";

const FormatBadge = ({ format }: { format: Reading["format"] }) => (
  <Badge tone={FORMAT[format][1]}>{FORMAT[format][0]}</Badge>
);

export default function Page() {
  const [filter, setFilter] = useState<Filter>("pending");
  const [picked, setPicked] = useState<string | null>(null);
  const rows = useApi<Row[]>("/readings", 5000);
  const groups = useApi<Group[]>("/readings/summary", 5000);
  const pending = rows.data?.filter((r) => !r.review) ?? [];
  const shown = filter === "pending" ? pending : (rows.data ?? []).filter((r) => filter === "all" || r.review);
  // La elegida sigue abierta aunque al revisarla salga de la lista.
  const current = rows.data?.find((r) => r.id === picked) ?? shown[0];

  return (
    <div className="space-y-4">
      <PageTitle title="Lecturas" />
      <p className="max-w-3xl text-sm text-muted">
        Qué se ha entendido de cada PDF o correo. Un formato conocido se lee sin IA. Los demás se leen con IA y una persona los
        confirma antes de decidir.
      </p>
      {(rows.error || groups.error) && <ErrorNote>{rows.error ?? groups.error}</ErrorNote>}
      <Panel title="Aciertos por bróker y formato, últimos 30 días">
        {groups.data?.length === 0 ? (
          <Empty>Todavía no ha llegado ningún PDF.</Empty>
        ) : (
          <Table head={["Bróker", "Tipo", "Formato", "PDF", "Revisados", "Datos bien leídos", "Qué falla o cambia"]}>
            {groups.data?.map((g) => (
              <tr key={`${g.broker_id}${g.kind}${g.format}`}>
                <Cell>{g.broker_id}</Cell>
                <Cell>{KIND[g.kind]}</Cell>
                <Cell>
                  <FormatBadge format={g.format} />
                </Cell>
                <Cell>{num(g.total)}</Cell>
                <Cell>{num(g.reviewed)}</Cell>
                <Cell>{g.accuracy == null ? "–" : pct(g.accuracy, 1)}</Cell>
                <Cell className="text-muted">
                  {[...g.worst.map((w) => `Mal leído: ${w}`), ...g.differences].join(". ") || "–"}
                </Cell>
              </tr>
            ))}
          </Table>
        )}
      </Panel>
      <TryPdf />
      <Tabs
        value={filter}
        onChange={(f) => {
          setFilter(f);
          setPicked(null);
        }}
        options={[
          { id: "pending", label: "Por revisar", count: pending.length },
          { id: "reviewed", label: "Revisadas" },
          { id: "all", label: "Todas" },
        ]}
      />
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[18rem_1fr]">
        <Panel className="self-start">
          {rows.data && shown.length === 0 && <Empty>No hay lecturas aquí.</Empty>}
          <ul className="max-h-[70vh] divide-y divide-line overflow-y-auto">
            {shown.map((r) => (
              <li key={r.id}>
                <button
                  type="button"
                  aria-pressed={current?.id === r.id}
                  onClick={() => setPicked(r.id)}
                  className={`w-full space-y-1 px-4 py-2.5 text-left text-sm ${
                    current?.id === r.id ? "bg-brand-soft" : "hover:bg-canvas"
                  }`}
                >
                  <span className="block font-medium">{r.title || r.filename}</span>
                  <span className="block text-xs text-muted">
                    {r.id} · {KIND[r.kind]} · {when(r.created_at)}
                  </span>
                  <span className="flex flex-wrap gap-1">
                    <FormatBadge format={r.reading.format} />
                    {r.doubts.length > 0 && <Badge tone="bad">{num(r.doubts.length)} dudosos</Badge>}
                    {r.review && (
                      <Badge tone={r.review.wrong.length ? "warn" : "ok"}>
                        {r.review.wrong.length ? `${num(r.review.wrong.length)} mal` : "Correcta"}
                      </Badge>
                    )}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </Panel>
        {current && (
          <Detail
            key={current.id}
            row={current}
            onReviewed={() => {
              setPicked(current.id);
              rows.reload();
              groups.reload();
            }}
          />
        )}
      </div>
    </div>
  );
}

function Detail({ row, onReviewed }: { row: Row; onReviewed: () => void }) {
  const { data: c, error, reload } = useApi<CaseDetail>(`/cases/${row.id}`, 5000);
  const [focus, setFocus] = useFocus(c);
  if (error) return <ErrorNote>{error}</ErrorNote>;
  if (!c) return <Empty>Cargando…</Empty>;
  const { reading } = row;
  return (
    <section className="min-w-0 space-y-4">
      <Panel>
        <CaseHeader c={c} />
        <div className="space-y-1 border-t border-line px-4 py-2 text-sm">
          <p>
            <FormatBadge format={reading.format} /> {reading.name && `Formato ${reading.name}.`}{" "}
            {reading.ocr_pages.length > 0 && `Páginas leídas con OCR: ${reading.ocr_pages.join(", ")}.`}
          </p>
          {reading.unread_pages.length > 0 && (
            <p className="text-bad">Páginas sin leer: {reading.unread_pages.join(", ")}.</p>
          )}
          {reading.differences.map((d) => (
            <p key={d} className="text-warn">
              {d}
            </p>
          ))}
        </div>
      </Panel>
      <div className="grid min-w-0 grid-cols-1 gap-4 2xl:grid-cols-2">
        <DocumentViewer c={c} focus={focus} onFocus={setFocus} />
        <ReviewFields
          c={c}
          row={row}
          focus={focus}
          onFocus={setFocus}
          onDone={() => {
            onReviewed();
            setTimeout(reload, 1200);
          }}
        />
      </div>
    </section>
  );
}

function ReviewFields({
  c,
  row,
  focus,
  onFocus,
  onDone,
}: {
  c: CaseDetail;
  row: Row;
  focus: Focus;
  onFocus: (f: Focus) => void;
  onDone: () => void;
}) {
  const { user, users, call } = useSession();
  const { busy, run } = useAction();
  const [wrong, setWrong] = useState<Record<string, string>>({});
  const waiting = c.status === "PENDING_REVIEW";
  const canReview = !row.review && !isReadOnly(user);
  const count = new Set([...Object.keys(wrong), ...row.corrected]).size;
  const fields = c.data.extraction?.fields ?? {};

  const send = () =>
    run(async () => {
      await call(`/readings/${c.id}/review`, "POST", { wrong });
      onDone();
      const fixed = waiting && Object.values(wrong).some((v) => v.trim());
      return fixed ? "Lectura revisada. Se recalcula el expediente con los datos corregidos." : "Lectura revisada";
    });

  return (
    <Panel title="Lo que se ha entendido" className="self-start" aside={<StatusBadge status={c.status} />}>
      <ul className="divide-y divide-line text-sm">
        {c.field_specs.map((spec) => {
          const e = fields[spec.name];
          const marked = spec.name in wrong;
          const failed = row.review?.wrong.includes(spec.name) || row.corrected.includes(spec.name);
          return (
            <li key={spec.name} className={`px-4 py-2 ${marked || failed ? "bg-bad-soft" : ""}`}>
              <div className="grid grid-cols-[1fr_auto] items-start gap-3">
                <button
                  type="button"
                  disabled={!e?.page}
                  aria-pressed={!!e?.page && e.page === focus.page && e.quote === focus.quote}
                  onClick={() => onFocus({ page: e?.page ?? 1, quote: e?.quote ?? null, source: e?.source })}
                  className="min-w-0 text-left enabled:hover:underline"
                >
                  <span className="block text-xs text-muted">
                    {spec.label}
                    {e?.page && ` · pág. ${e.page}`}
                  </span>
                  <span className="font-medium break-words">{display(spec, e)}</span>
                  {e?.note && <span className="block text-xs text-muted">{e.note}</span>}
                </button>
                <span className="flex items-center gap-3">
                  {e && (e.value != null || spec.critical) && <Confidence e={e} />}
                  {canReview && (
                    <label className="flex items-center gap-1.5">
                      <input
                        type="checkbox"
                        aria-label={`${spec.label} está mal leído`}
                        checked={marked}
                        onChange={() => {
                          const { [spec.name]: _, ...rest } = wrong;
                          setWrong(marked ? rest : { ...wrong, [spec.name]: "" });
                        }}
                      />
                      Mal
                    </label>
                  )}
                </span>
              </div>
              {marked && !row.review && waiting && (
                <input
                  aria-label={`Valor correcto de ${spec.label}`}
                  placeholder="Valor correcto, si lo sabes"
                  value={wrong[spec.name]}
                  onChange={(ev) => setWrong({ ...wrong, [spec.name]: ev.target.value })}
                  className="mt-1 w-full rounded-md border border-line bg-surface px-2 py-1"
                />
              )}
            </li>
          );
        })}
      </ul>
      <div className="space-y-2 border-t border-line p-4 text-sm">
        {row.review ? (
          <p>
            Revisada por {users.find((u) => u.username === row.review?.reviewer)?.name ?? row.review.reviewer},{" "}
            {when(row.review.at)}.
          </p>
        ) : !canReview ? (
          <p className="text-muted">Sin revisar.</p>
        ) : (
          <>
            <Button variant="primary" disabled={busy} onClick={send}>
              {count === 0 ? "Todo está bien leído" : `Registrar ${num(count)} ${count === 1 ? "dato mal leído" : "datos mal leídos"}`}
            </Button>
            <p className="text-xs text-muted">
              {waiting
                ? "Los valores que escribas corrigen el expediente. La aprobación se hace después, en su pantalla."
                : "Este expediente ya no espera a nadie: se anota el error, pero no cambia lo decidido."}
            </p>
          </>
        )}
      </div>
    </Panel>
  );
}

/** Para probar un formato nuevo antes de que un bróker lo use. */
function TryPdf() {
  const { call } = useSession();
  const { busy, run } = useAction();
  const [kind, setKind] = useState("");
  const [found, setFound] = useState<(Preview & { file: string }) | null>(null);

  const read = (file: File | undefined) =>
    file &&
    run(async () => {
      const form = new FormData();
      form.set("file", file);
      if (kind) form.set("kind", kind);
      setFound(null);
      setFound({ ...(await call<Preview>("/readings/preview", "POST", form)), file: file.name });
    });

  return (
    <Panel
      title="Probar un PDF"
      aside={found && <Button onClick={() => setFound(null)}>Cerrar resultado</Button>}
    >
      <div className="flex flex-wrap items-center gap-3 px-4 py-3 text-sm">
        <label className="flex items-center gap-2">
          <span className="text-muted">Tipo</span>
          <select
            value={kind}
            onChange={(e) => setKind(e.target.value)}
            className="rounded-md border border-line bg-surface px-2 py-1.5"
          >
            <option value="">Reconocerlo</option>
            {Object.entries(KIND)
              .filter(([id]) => id !== "PAYOUT")
              .map(([id, label]) => (
                <option key={id} value={id}>
                  {label}
                </option>
              ))}
          </select>
        </label>
        <input
          type="file"
          accept="application/pdf"
          aria-label="PDF que quieres probar"
          disabled={busy}
          className="max-w-full min-w-0"
          onChange={(e) => {
            read(e.target.files?.[0]);
            e.target.value = "";
          }}
        />
        <span className="text-muted">{busy ? "Leyendo…" : "No crea ningún expediente ni guarda el PDF."}</span>
      </div>
      {found && (
        <div className="border-t border-line">
          <p className="px-4 pt-3 text-sm">
            <strong>{found.file}</strong> · {KIND[found.kind]} · <FormatBadge format={found.extraction.reading.format} />
          </p>
          <p className="px-4 py-2 text-sm text-muted">
            {found.needs_person ?? "Se lee sin IA y sin que nadie lo confirme."} {found.extraction.summary}
            {readBy(found.extraction)}
          </p>
          {found.sorting && (
            <div className="px-4 pb-2">
              <SortedBy s={found.sorting} />
            </div>
          )}
          <Table head={["Dato", "Valor", "Página", "Confianza"]}>
            {Object.entries(found.extraction.fields).map(([name, e]) => (
              <tr key={name}>
                <Cell className="text-muted">{name}</Cell>
                <Cell className="font-medium">{show(e.value)}</Cell>
                <Cell>{e.page ?? "–"}</Cell>
                <Cell>
                  <Confidence e={e} />
                </Cell>
              </tr>
            ))}
          </Table>
        </div>
      )}
    </Panel>
  );
}

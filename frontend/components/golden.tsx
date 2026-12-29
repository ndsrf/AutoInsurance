"use client";

import { useState, type ReactNode } from "react";
import { KIND, ROUTE, show } from "@/lib/format";
import { useAction, useApi, useSession } from "@/lib/session";
import type { CaseDetail } from "@/lib/types";
import { isSenior, useMyLimit, type Lob } from "./team";
import { Badge, Button, Cell, Empty, ErrorNote, Panel, Table } from "./ui";

interface Built {
  kind: string;
  title: string;
  pages: string[];
  expected: { route: string; fields: Record<string, unknown> };
}

interface Preview {
  case: Built;
  doubts: string[];
  warnings: string[];
  seen: string;
  today: { ok: boolean; got: string; wrong_fields: Record<string, { expected: unknown; got: unknown }> };
}

interface GoldenCase extends Built {
  id: string;
  saved_by: string;
  saved_on: string;
}

const ROUTES = ["AUTO_APPROVE", "HUMAN_REVIEW", "AUTO_REJECT"];
const input = "mt-1 w-full rounded-md border border-line bg-surface px-2 py-1.5";
// Lo que pone el servidor en lugar de un dato personal.
const MASKS =
  /(\[nombre\]|\[oculto\]|\[referencia\]|Titular Ficticio|Calle Ficticia 1, Localidad Ficticia|correo@ficticio\.example|600 000 000|00000000T|B00000000|ES00(?: 0000){5})/;

function Pages({ pages }: { pages: string[] }) {
  return (
    <div className="max-h-96 space-y-3 overflow-y-auto rounded-md border border-line bg-canvas p-3 text-xs">
      {pages.map((text, i) => (
        <div key={i}>
          <p className="font-semibold text-muted">Página {i + 1}</p>
          <p className="break-words whitespace-pre-wrap">
            {text.split(MASKS).map((part, n) =>
              n % 2 ? (
                <mark key={n} className="rounded bg-mark/60 px-0.5">
                  {part}
                </mark>
              ) : (
                part
              ),
            )}
          </p>
        </div>
      ))}
    </div>
  );
}

/** Guarda el expediente como caso de prueba, sin datos personales. Solo suscripción sénior. */
export function SaveGoldenCase({ c }: { c: CaseDetail }) {
  const { user, call } = useSession();
  const { busy, run } = useAction();
  const [open, setOpen] = useState(false);
  const [title, setTitle] = useState("");
  const [route, setRoute] = useState("");
  const [fields, setFields] = useState<Record<string, string>>({});
  const [hide, setHide] = useState<string[]>([]);
  const [word, setWord] = useState("");
  const [shown, setShown] = useState<Preview | null>(null);
  const [checked, setChecked] = useState(false);
  const limit = useMyLimit((c.data.review?.lob ?? c.kind) as Lob);

  const possible = (c.kind === "PROPERTY" || c.kind === "LIFE") && !!c.document && !!c.data.decision;
  if (!possible || !isSenior(user) || limit <= 0) return null;
  const specs = c.field_specs.filter((s) => s.critical);

  const start = () => {
    const read = c.data.extraction?.fields ?? {};
    const text = (v: unknown) => (typeof v === "number" ? String(v).replace(".", ",") : v == null ? "" : show(v));
    // Lo que contestó el bróker no está en la solicitud, que es lo que se guarda.
    setFields(Object.fromEntries(specs.map((s) => [s.name, read[s.name]?.source ? "" : text(read[s.name]?.value)])));
    setTitle("");
    setRoute("");
    setHide([]);
    setShown(null);
    setChecked(false);
    setOpen(true);
  };
  // Cualquier cambio obliga a volver a mirar el texto.
  const edit = (change: () => void) => {
    change();
    setShown(null);
    setChecked(false);
  };
  const body = (words: string[]) => ({ title, route, fields, hide: words });
  const preview = (words = hide) =>
    run(async () => {
      setChecked(false);
      setShown(await call<Preview>(`/qa/cases/${c.id}/golden/preview`, "POST", body(words)));
    });
  const conceal = (term: string) => {
    if (!term.trim() || hide.includes(term.trim())) return;
    const words = [...hide, term.trim()];
    setHide(words);
    setWord("");
    preview(words);
  };
  const save = () =>
    run(async () => {
      const saved = await call<GoldenCase>(`/qa/cases/${c.id}/golden`, "POST", { ...body(hide), seen: shown?.seen });
      setOpen(false);
      return `Caso ${saved.id} guardado en el Golden Dataset`;
    });

  if (!open)
    return (
      <Panel title="¿Ves algo raro?">
        <div className="space-y-2 p-4 text-sm">
          <p className="text-muted">Guárdalo sin datos personales y las próximas versiones del agente tendrán que acertarlo.</p>
          <Button onClick={start}>Guardar en el Golden Dataset</Button>
        </div>
      </Panel>
    );

  const wrong = Object.entries(shown?.today.wrong_fields ?? {});
  const label = (name: string) => specs.find((s) => s.name === name)?.label ?? name;
  return (
    <Panel title="Guardar en el Golden Dataset" aside={<Button onClick={() => setOpen(false)}>Cancelar</Button>}>
      <form
        aria-label="Guardar en el Golden Dataset"
        className="space-y-3 p-4 text-sm"
        onSubmit={(e) => {
          e.preventDefault();
          preview();
        }}
      >
        <label className="block">
          <span className="text-muted">Qué tiene de raro</span>
          <input
            required
            maxLength={120}
            value={title}
            onChange={(e) => edit(() => setTitle(e.target.value))}
            className={input}
          />
        </label>
        <label className="block">
          <span className="text-muted">Decisión que debería salir</span>
          <select required value={route} onChange={(e) => edit(() => setRoute(e.target.value))} className={input}>
            <option value="">Elige la decisión</option>
            {ROUTES.map((r) => (
              <option key={r} value={r}>
                {ROUTE[r]}
              </option>
            ))}
          </select>
        </label>
        <fieldset className="space-y-2">
          <legend className="text-muted">
            Datos correctos, tal como están en el documento. Deja vacío lo que no se deba comprobar.
          </legend>
          {specs.map((s) => (
            <label key={s.name} className="grid gap-1 sm:grid-cols-[10rem_1fr] sm:items-center">
              <span className="text-muted">{s.label}</span>
              <input
                className="rounded-md border border-line bg-surface px-2 py-1"
                value={fields[s.name] ?? ""}
                onChange={(e) => edit(() => setFields({ ...fields, [s.name]: e.target.value }))}
              />
            </label>
          ))}
        </fieldset>
        {!shown && (
          <Button type="submit" variant="primary" disabled={busy}>
            Ver cómo queda sin datos personales
          </Button>
        )}
      </form>
      {shown && (
        <div className="space-y-3 border-t border-line p-4 text-sm">
          <p>
            Esto es lo que se guarda. El título queda como <strong>{shown.case.title}</strong>. Lo marcado es ficticio y de las
            fechas solo queda el año.
          </p>
          <Pages pages={shown.case.pages} />
          {shown.warnings.map((w) => (
            <p key={w} className="rounded-md bg-warn-soft px-3 py-1.5 text-warn">
              {w}
            </p>
          ))}
          {shown.doubts.length > 0 && (
            <div>
              <p className="text-muted">¿Alguna de estas palabras identifica a alguien? Púlsala para ocultarla.</p>
              <div className="mt-1 flex flex-wrap gap-1.5">
                {shown.doubts.map((d) => (
                  <Button key={d} disabled={busy} aria-label={`Ocultar ${d}`} onClick={() => conceal(d)}>
                    {d}
                  </Button>
                ))}
              </div>
            </div>
          )}
          <form
            className="flex items-end gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              conceal(word);
            }}
          >
            <label className="flex-1">
              <span className="text-muted">Ocultar otra palabra o frase</span>
              <input value={word} onChange={(e) => setWord(e.target.value)} className={input} />
            </label>
            <Button type="submit" disabled={busy || !word.trim()}>
              Ocultar
            </Button>
          </form>
          {shown.today.ok ? (
            <p className="rounded-md bg-ok-soft px-3 py-1.5 text-ok">
              La versión activa ya acierta este caso. Guardarlo evita que una versión futura lo falle.
            </p>
          ) : (
            <div className="rounded-md bg-warn-soft px-3 py-1.5 text-warn">
              <p>
                La versión activa falla este caso. Una versión nueva que también lo falle puede quedar bloqueada.
              </p>
              {shown.today.got !== shown.case.expected.route && (
                <p>
                  Hoy sale «{ROUTE[shown.today.got] ?? shown.today.got}» y debería salir «
                  {ROUTE[shown.case.expected.route]}».
                </p>
              )}
              {wrong.map(([name, w]) => (
                <p key={name}>
                  {label(name)}: hoy lee «{show(w.got)}» y debería leer «{show(w.expected)}».
                </p>
              ))}
            </div>
          )}
          <label className="flex items-start gap-2">
            <input
              type="checkbox"
              className="mt-1"
              checked={checked}
              onChange={(e) => setChecked(e.target.checked)}
            />
            He leído el texto y no identifica a nadie, y la decisión y los datos son los correctos.
          </label>
          <Button variant="primary" disabled={busy || !checked} onClick={save}>
            Guardar caso
          </Button>
        </div>
      )}
    </Panel>
  );
}

export function GoldenCases({ kind, name }: { kind: string; name: (user: string) => string }) {
  const { user, call } = useSession();
  const { busy, run } = useAction();
  const { data, error, reload } = useApi<GoldenCase[]>("/qa/golden-cases", 5000);
  const [open, setOpen] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const rows = data?.filter((g) => !kind || g.kind === kind);
  const senior = user.roles.includes("senior_underwriter");
  const toggle = (id: string) => {
    setOpen(open === id ? null : id);
    setReason("");
  };
  const withdraw = (id: string) =>
    run(async () => {
      await call(`/qa/golden-cases/${id}/withdraw`, "POST", { reason });
      setOpen(null);
      await reload();
      return `Caso ${id} retirado y borrado`;
    });

  let content: ReactNode = <Empty>Cargando…</Empty>;
  if (rows?.length === 0)
    content = <Empty>Todavía no se ha guardado ninguno. Se guardan desde un expediente de Property o Life.</Empty>;
  else if (rows)
    content = (
      <Table head={["Caso", "Qué tiene de raro", "Decisión esperada", "Guardado por", "Acción"]}>
        {rows.map((g) => (
          <tr key={g.id}>
            <Cell className="whitespace-nowrap">
              {g.id} <Badge>{KIND[g.kind] ?? g.kind}</Badge>
            </Cell>
            <Cell className="min-w-56">
              {g.title}
              {open === g.id && (
                <div className="mt-2 space-y-2">
                  <Pages pages={g.pages} />
                  {senior && (
                    <form
                      className="flex items-end gap-2"
                      onSubmit={(e) => {
                        e.preventDefault();
                        withdraw(g.id);
                      }}
                    >
                      <label className="flex-1">
                        <span className="text-muted">Motivo para retirarlo</span>
                        <input required value={reason} onChange={(e) => setReason(e.target.value)} className={input} />
                      </label>
                      <Button type="submit" variant="danger" disabled={busy || !reason.trim()}>
                        Retirar y borrar
                      </Button>
                    </form>
                  )}
                </div>
              )}
            </Cell>
            <Cell>{ROUTE[g.expected.route] ?? g.expected.route}</Cell>
            <Cell className="whitespace-nowrap">
              {name(g.saved_by)}
              <span className="block text-xs text-muted">{new Date(g.saved_on).toLocaleDateString("es-ES")}</span>
            </Cell>
            <Cell>
              <Button aria-expanded={open === g.id} aria-label={`Ver ${g.id}`} onClick={() => toggle(g.id)}>
                {open === g.id ? "Cerrar" : "Ver"}
              </Button>
            </Cell>
          </tr>
        ))}
      </Table>
    );
  return (
    <Panel title="Casos guardados en el Golden Dataset">
      {error && <ErrorNote>{error}</ErrorNote>}
      {!error && content}
    </Panel>
  );
}

"use client";

import { useState, type ReactNode } from "react";
import { KIND, RIGHT_TYPE, ROUTE, show } from "@/lib/format";
import { useAction, useApi, useSession } from "@/lib/session";
import type { Area, CaseDetail } from "@/lib/types";
import { isSenior, useMyLimit } from "./team";
import { Badge, Button, Cell, Empty, ErrorNote, Panel, Table } from "./ui";

interface Built {
  kind: string;
  title: string;
  pages: string[];
  /** Lo que decide el agente, o el tipo si es un caso de la Clasificación. */
  expected: { route?: string; fields?: Record<string, unknown>; label?: string };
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
const answer = (a?: string) => (a && (ROUTE[a] ?? RIGHT_TYPE[a])) ?? a;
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

/** Lo que hay que mirar antes de guardar: el texto anonimizado, lo dudoso y si la versión activa ya lo acierta. */
function Review({
  shown,
  busy,
  onHide,
  children,
  statement,
  onSave,
}: {
  shown: Preview;
  busy: boolean;
  onHide: (term: string) => void;
  children: ReactNode;
  statement: string;
  onSave: () => void;
}) {
  const [word, setWord] = useState("");
  const [checked, setChecked] = useState(false);
  return (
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
              <Button key={d} disabled={busy} aria-label={`Ocultar ${d}`} onClick={() => onHide(d)}>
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
          onHide(word);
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
          <p>La versión activa falla este caso. Una versión nueva que también lo falle puede quedar bloqueada.</p>
          {children}
        </div>
      )}
      <label className="flex items-start gap-2">
        <input type="checkbox" className="mt-1" checked={checked} onChange={(e) => setChecked(e.target.checked)} />
        {statement}
      </label>
      <Button variant="primary" disabled={busy || !checked} onClick={onSave}>
        Guardar caso
      </Button>
    </div>
  );
}

/** El ida y vuelta con el servidor. Cualquier cambio obliga a volver a mirar el texto. */
function useSaving(path: string, onSaved: () => void) {
  const { call } = useSession();
  const { busy, run } = useAction();
  const [hide, setHide] = useState<string[]>([]);
  const [shown, setShown] = useState<Preview | null>(null);
  const preview = (body: object, words = hide) =>
    run(async () => {
      setShown(await call<Preview>(`${path}/preview`, "POST", { ...body, hide: words }));
    });
  return {
    busy,
    shown,
    forget: () => setShown(null),
    reset: () => {
      setHide([]);
      setShown(null);
    },
    preview: (body: object) => preview(body),
    conceal: (term: string, body: object) => {
      if (!term.trim() || hide.includes(term.trim())) return;
      const words = [...hide, term.trim()];
      setHide(words);
      preview(body, words);
    },
    save: (body: object) =>
      run(async () => {
        const saved = await call<GoldenCase>(path, "POST", { ...body, hide, seen: shown?.seen });
        onSaved();
        return `Caso ${saved.id} guardado en el Golden Dataset`;
      }),
  };
}

/** Guarda el expediente como caso de prueba, sin datos personales. Solo suscripción sénior. */
export function SaveGoldenCase({ c }: { c: CaseDetail }) {
  const { user } = useSession();
  const [open, setOpen] = useState<"decision" | "type" | null>(null);
  const [title, setTitle] = useState("");
  const [route, setRoute] = useState("");
  const [fields, setFields] = useState<Record<string, string>>({});
  const saving = useSaving(`/qa/cases/${c.id}/golden`, () => setOpen(null));
  const { busy, shown } = saving;
  const limit = useMyLimit((c.data.review?.area ?? c.kind) as Area);

  const possible = (c.kind === "PROPERTY" || c.kind === "LIFE") && !!c.document;
  if (!possible || !isSenior(user) || limit <= 0) return null;
  const specs = c.field_specs.filter((s) => s.critical);

  const start = () => {
    const read = c.data.extraction?.fields ?? {};
    const text = (v: unknown) => (typeof v === "number" ? String(v).replace(".", ",") : v == null ? "" : show(v));
    // Lo que contestó el bróker no está en la solicitud, que es lo que se guarda.
    setFields(Object.fromEntries(specs.map((s) => [s.name, read[s.name]?.source ? "" : text(read[s.name]?.value)])));
    setTitle("");
    setRoute("");
    saving.reset();
    setOpen("decision");
  };
  const edit = (change: () => void) => {
    change();
    saving.forget();
  };
  const body = { title, route, fields };

  if (open === "type") return <SaveRightType c={c} onClose={() => setOpen(null)} />;
  if (!open)
    return (
      <Panel title="¿Ves algo raro?">
        <div className="space-y-2 p-4 text-sm">
          <p className="text-muted">Guárdalo sin datos personales y las próximas versiones del agente tendrán que acertarlo.</p>
          <div className="flex flex-wrap gap-2">
            {c.data.decision && <Button onClick={start}>Guardar en el Golden Dataset</Button>}
            <Button onClick={() => setOpen("type")}>Corregir el tipo de un documento</Button>
          </div>
        </div>
      </Panel>
    );

  const wrong = Object.entries(shown?.today.wrong_fields ?? {});
  const label = (name: string) => specs.find((s) => s.name === name)?.label ?? name;
  return (
    <Panel title="Guardar en el Golden Dataset" aside={<Button onClick={() => setOpen(null)}>Cancelar</Button>}>
      <form
        aria-label="Guardar en el Golden Dataset"
        className="space-y-3 p-4 text-sm"
        onSubmit={(e) => {
          e.preventDefault();
          saving.preview(body);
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
        {!shown && <Look busy={busy} />}
      </form>
      {shown && (
        <Review
          key={shown.seen}
          shown={shown}
          busy={busy}
          onHide={(term) => saving.conceal(term, body)}
          statement="He leído el texto y no identifica a nadie, y la decisión y los datos son los correctos."
          onSave={() => saving.save(body)}
        >
          {shown.today.got !== shown.case.expected.route && (
            <p>
              Hoy sale «{answer(shown.today.got)}» y debería salir «{answer(shown.case.expected.route)}».
            </p>
          )}
          {wrong.map(([name, w]) => (
            <p key={name}>
              {label(name)}: hoy lee «{show(w.got)}» y debería leer «{show(w.expected)}».
            </p>
          ))}
        </Review>
      )}
    </Panel>
  );
}

const Look = ({ busy }: { busy: boolean }) => (
  <Button type="submit" variant="primary" disabled={busy}>
    Ver cómo queda sin datos personales
  </Button>
);

/** Dice qué es de verdad un documento. El expediente no cambia: solo sirve para evaluar la Clasificación. */
function SaveRightType({ c, onClose }: { c: CaseDetail; onClose: () => void }) {
  const [title, setTitle] = useState("");
  const [label, setLabel] = useState("");
  const [source, setSource] = useState(0);
  const saving = useSaving(`/qa/cases/${c.id}/golden-type`, onClose);
  const { busy, shown } = saving;
  const body = { title, label, source };
  const documents = [c.document, ...(c.data.replies ?? []).map((r) => r.document)];
  return (
    <Panel title="Corregir el tipo de un documento" aside={<Button onClick={onClose}>Cancelar</Button>}>
      <form
        aria-label="Corregir el tipo de un documento"
        className="space-y-3 p-4 text-sm"
        onChange={saving.forget}
        onSubmit={(e) => {
          e.preventDefault();
          saving.preview(body);
        }}
      >
        <p className="text-muted">
          Este expediente no cambia. Las próximas versiones de la Clasificación tendrán que reconocer un documento así.
        </p>
        <label className="block">
          <span className="text-muted">Documento</span>
          <select value={source} onChange={(e) => setSource(Number(e.target.value))} className={input}>
            {documents.map(
              (d, i) =>
                d && (
                  <option key={i} value={i}>
                    {d.filename}
                  </option>
                ),
            )}
          </select>
        </label>
        <label className="block">
          <span className="text-muted">Qué es</span>
          <select required value={label} onChange={(e) => setLabel(e.target.value)} className={input}>
            <option value="">Elige el tipo</option>
            {Object.entries(RIGHT_TYPE).map(([id, text]) => (
              <option key={id} value={id}>
                {text}
              </option>
            ))}
          </select>
        </label>
        <label className="block">
          <span className="text-muted">Qué tiene de raro</span>
          <input required maxLength={120} value={title} onChange={(e) => setTitle(e.target.value)} className={input} />
        </label>
        {!shown && <Look busy={busy} />}
      </form>
      {shown && (
        <Review
          key={shown.seen}
          shown={shown}
          busy={busy}
          onHide={(term) => saving.conceal(term, body)}
          statement="He leído el texto y no identifica a nadie, y el tipo es el correcto."
          onSave={() => saving.save(body)}
        >
          <p>
            Hoy sale «{answer(shown.today.got)}» y debería salir «{answer(shown.case.expected.label)}».
          </p>
        </Review>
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
      <Table head={["Caso", "Qué tiene de raro", "Debe salir", "Guardado por", "Acción"]}>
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
            <Cell>{answer(g.expected.route ?? g.expected.label)}</Cell>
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

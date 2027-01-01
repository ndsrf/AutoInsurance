"use client";

import { useEffect, useRef, useState } from "react";
import { mayLeave, unsaved } from "@/lib/guard";
import { ApiError, useSession } from "@/lib/session";
import { Button, Tabs } from "../ui";
import { CasesEditor, matches } from "./cases";
import { CriteriaEditor } from "./criteria";
import { INPUT, Labelled, Problems } from "./inputs";
import { DerivedEditor } from "./derived";
import { AddLine, LineEditor } from "./line";
import {
  basesOf,
  clean,
  factsOf,
  isLineClaims,
  lineOf,
  linesUsing,
  lookupsOf,
  sectionOf,
  sectionsOf,
  type Catalogue,
  type Content,
  type FullVersion,
  type Integration,
  type RuleLine,
  type Section,
  type SectionKey,
  type Tool,
  type Trial,
  coversOf,
} from "./model";
import { FieldsEditor } from "./own-fields";
import { PriceEditor } from "./price";
import { ReadingTrial } from "./reading";
import { TermsEditor } from "./terms";
import { LinkCards } from "./links";
import { AddService, ToolCards } from "./tools";

/** Desde dónde se edita. Con `draft`, se guarda sobre ese borrador; sin él, se crea otro. */
export interface Source {
  content: Content;
  draft?: string;
  from: string;
  notes: string;
  section: SectionKey;
}

export function Editor({
  source,
  catalogue,
  onSaved,
  onClose,
}: {
  source: Source;
  catalogue: Catalogue;
  onSaved: (v: FullVersion) => void;
  onClose: () => void;
}) {
  const { call, notify } = useSession();
  // Copia al abrir: el refresco periódico no pisa lo que se escribe.
  const [content, setContent] = useState(() => structuredClone(source.content));
  const [initial] = useState(() => JSON.stringify(source.content));
  const [notes, setNotes] = useState(source.notes);
  const [key, setKey] = useState(source.section);
  const [busy, setBusy] = useState(false);
  const [problems, setProblems] = useState<string[]>([]);
  const [trial, setTrial] = useState<{ own: Trial[]; of: string; content: Content } | null>(null);
  const form = useRef<HTMLFormElement>(null);

  const now = JSON.stringify(content);
  const dirty = now !== initial || notes !== source.notes;

  useEffect(() => {
    unsaved.current = dirty;
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);
  useEffect(() => () => void (unsaved.current = false), []);

  const sections = sectionsOf(content, catalogue);
  const info = sections.find((s) => s.key === key)!;
  const section = sectionOf(content, key);
  const line = lineOf(content, key);
  const facts = factsOf(info, section);
  const edit = (change: (c: Content) => void) =>
    setContent((c) => {
      const next = structuredClone(c);
      change(next);
      return next;
    });
  const update = (change: (s: Section) => void) => edit((c) => change(sectionOf(c, key)));
  const updateLine = (change: (l: RuleLine) => void) => edit((c) => change(lineOf(c, key)!));

  const addLine = (added: RuleLine) => {
    edit((c) => void (c.ramos = [...c.ramos, added]));
    setKey(added.id);
  };
  const removeLine = () => {
    setKey(sections.find((s) => lineOf(content, s.key)?.id !== line?.id)!.key);
    edit((c) => void (c.ramos = c.ramos.filter((x) => x.id !== line?.id)));
  };

  /** Con el mismo id sustituye a la que había. */
  const addTool = (tool: Tool) => {
    edit((c) => {
      const lista = [...(c.herramientas?.lista ?? []).filter((t) => t.id !== tool.id), tool];
      c.herramientas = { ...(c.herramientas ?? { criterios: [], pruebas: { casos: [], documentos: {} }, condiciones: {} }), lista };
    });
    setKey("herramientas");
  };
  const removeTool = (id: string) => {
    const last = content.herramientas?.lista.length === 1;
    if (last) setKey(sections[0].key);
    edit((c) => {
      c.herramientas = last ? null : { ...c.herramientas!, lista: c.herramientas!.lista.filter((t) => t.id !== id) };
      // Si el producto tiene una Consulta con ese id, los ramos vuelven a usarla.
      if (!catalogue.new_line.lookups.some((l) => l.id === id))
        for (const x of linesUsing(c, id)) x.consultas = x.consultas.filter((u) => u.consulta !== id);
    });
  };

  const addLink = (link: Integration) => {
    edit((c) => {
      const lista = [...(c.integraciones?.lista ?? []).filter((x) => x.id !== link.id), link];
      c.integraciones = {
        ...(c.integraciones ?? { criterios: [], pruebas: { casos: [], documentos: {} }, condiciones: {}, eiac: null }),
        lista,
      };
    });
    setKey("integraciones");
  };
  const removeLink = (id: string) => {
    const box = content.integraciones!;
    const lista = box.lista.filter((x) => x.id !== id);
    const last = !lista.length && !box.eiac;
    if (last) setKey(sections[0].key);
    edit((c) => void (c.integraciones = last ? null : { ...c.integraciones!, lista }));
  };

  /** El navegador enfoca el primer campo mal relleno; lo demás lo dice la API. */
  const attempt = async (action: () => Promise<void>) => {
    if (form.current && !form.current.checkValidity()) {
      const bad = form.current.querySelector<HTMLInputElement>(":invalid:not(fieldset)");
      for (let d = bad?.closest("details"); d; d = d.parentElement?.closest("details")) d.open = true;
      form.current.reportValidity();
      return;
    }
    setBusy(true);
    setProblems([]);
    try {
      await action();
    } catch (e) {
      if (e instanceof ApiError && e.status === 422) setProblems(e.details);
      else notify((e as Error).message, "bad");
    } finally {
      setBusy(false);
    }
  };

  const tryOut = () =>
    attempt(async () => {
      const sent = clean(content);
      const r = await call<{ own: Trial[] }>("/rules/try", "POST", { content: sent });
      setTrial({ own: r.own, of: now, content: sent });
      const failed = r.own.filter((t) => !t.ok).length;
      const where = sections.filter((s) => r.own.some((t) => t.section === s.key && !t.ok)).map((s) => s.label);
      notify(
        failed
          ? `${failed} de ${r.own.length} casos no coinciden, en ${where.join(", ")}`
          : `Coinciden los ${r.own.length} casos`,
        failed ? "bad" : "ok",
      );
    });

  const save = () =>
    attempt(async () => {
      const body = { content: clean(content), notes };
      const saved = source.draft
        ? await call<FullVersion>(`/rules/versions/${source.draft}`, "PUT", body)
        : await call<FullVersion>("/rules/drafts", "POST", body);
      unsaved.current = false;
      notify(`Borrador ${saved.version} guardado`);
      onSaved(saved);
    });

  // Los casos añadidos o quitados desde la última prueba dejan sin valor los resultados de la sección.
  const tried = trial?.own.filter((t) => t.section === key);
  const results = tried && tried.length === section.pruebas.casos.length ? tried : null;
  const failing = trial?.own.filter((t) => {
    const i = trial.own.filter((x) => x.section === t.section).indexOf(t);
    const known = sections.some((s) => s.key === t.section);
    const c = known && sectionOf(content, t.section).pruebas.casos[i];
    return !!c && !matches(c.esperado, t);
  }).length;

  return (
    <form
      ref={form}
      noValidate
      aria-label="Editor de reglas"
      className="min-w-0 space-y-4"
      onSubmit={(e) => {
        e.preventDefault();
        save();
      }}
      // Intro en un campo no guarda nada a medias.
      onKeyDown={(e) => e.key === "Enter" && e.target instanceof HTMLInputElement && e.preventDefault()}
    >
      <div>
        <h2 className="text-lg font-semibold">
          {source.draft ? `Editando el borrador ${source.draft}` : `Cambiando las reglas a partir de ${source.from}`}
        </h2>
        <p className="text-sm text-muted">Nada cambia hasta que guardes, evalúes y otra persona apruebe.</p>
      </div>
      <Tabs
        value={key}
        onChange={(next) => {
          if (form.current?.checkValidity() === false) form.current.reportValidity();
          else setKey(next);
        }}
        options={sections.map((s) => ({ id: s.key, label: s.label }))}
      />
      <div className="flex flex-wrap items-end gap-2">
        <AddLine key={content.ramos.length} taken={content.ramos.map((x) => x.id)} onAdd={addLine} />
        <AddService<Tool> kind="tool" onAdd={addTool} />
        <AddService<Integration> kind="integration" onAdd={addLink} />
      </div>
      {key === "herramientas" ? (
        <ToolCards content={content} onRemove={removeTool} />
      ) : key === "integraciones" ? (
        <LinkCards content={content} onRemove={removeLink} />
      ) : (
        <div key={key} className="space-y-4">
          {line && !isLineClaims(key) && (
            <LineEditor line={line} lookups={lookupsOf(content, catalogue.new_line.lookups)} update={updateLine} onRemove={removeLine} />
          )}
          <CriteriaEditor rules={section.criterios} facts={facts} info={info} update={(change) => update((s) => change(s.criterios))} />
          {section.prima && <PriceEditor price={section.prima} facts={facts} bases={line ? basesOf(line) : []} update={(change) => update((s) => change(s.prima!))} />}
          {line && !isLineClaims(key) && (
            <>
              <FieldsEditor line={line} info={info} update={updateLine} />
              <ReadingTrial content={content} section={key} />
              <DerivedEditor line={line} facts={facts} update={updateLine} />
            </>
          )}
          <TermsEditor section={key} line={line} terms={section.condiciones} covers={line && coversOf(line, key)} update={(change) => update((s) => change(s.condiciones))} />
          <CasesEditor
            section={section}
            info={info}
            facts={facts}
            results={results}
            stale={!!trial && trial.of !== now}
            busy={busy}
            onTry={tryOut}
            update={update}
          />
        </div>
      )}
      <div className="space-y-3 rounded-lg border border-line bg-surface p-4">
        <Problems list={problems} />
        {trial && (
          <p className={`text-sm font-medium ${failing ? "text-bad" : "text-ok"}`}>
            {failing ? `Casos que no coinciden: ${failing} de ${trial.own.length}` : `Coinciden los ${trial.own.length} casos probados`}
          </p>
        )}
        <Labelled label="Notas del cambio">
          <input maxLength={500} value={notes} onChange={(e) => setNotes(e.target.value)} className={INPUT} />
        </Labelled>
        <div className="flex flex-wrap items-center gap-2">
          <Button type="submit" variant="primary" disabled={busy || (!dirty && !source.draft)}>
            Guardar borrador
          </Button>
          <Button disabled={busy} onClick={tryOut}>
            Probar los casos
          </Button>
          <Button onClick={() => mayLeave() && onClose()}>Cerrar el editor</Button>
          {dirty && <span className="text-sm text-warn">Cambios sin guardar</span>}
        </div>
      </div>
    </form>
  );
}

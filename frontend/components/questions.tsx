"use client";

import { useState, type FormEvent } from "react";
import { isLine } from "@/lib/format";
import { useSession } from "@/lib/session";
import type { Answer, CaseDetail } from "@/lib/types";
import type { Focus } from "./case";
import { Button, Panel } from "./ui";

const KEPT = 3;

function suggestions(c: CaseDetail): string[] {
  const waiting = c.status === "PENDING_REVIEW" || c.status === "WAITING_BROKER";
  return [
    ...(waiting ? ["¿Por qué ha llegado a mí?", "¿Qué falta?"] : ["¿Por qué se decidió así?"]),
    ...(isLine(c.kind) ? ["¿Cómo se ha calculado la prima?"] : []),
    ...(c.kind === "CLAIM" ? ["¿Lo cubre la póliza?"] : []),
    "¿Qué ha pasado hasta ahora?",
  ];
}

/** Preguntas sobre el expediente. Contesta una IA que solo lee: cada frase lleva la cita que la respalda. */
export function AskCase({ c, onFocus }: { c: CaseDetail; onFocus: (f: Focus) => void }) {
  const { call } = useSession();
  const [text, setText] = useState("");
  const [asked, setAsked] = useState<string | null>(null);
  const [answers, setAnswers] = useState<Answer[]>([]);
  const [error, setError] = useState<string | null>(null);
  if (c.data.shredded) return null;

  const ask = async (question: string) => {
    setAsked(question);
    setError(null);
    try {
      const found = await call<Answer>(`/cases/${c.id}/questions`, "POST", { text: question });
      setAnswers((old) => [found, ...old].slice(0, KEPT));
      setText("");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setAsked(null);
    }
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!asked && text.trim().length >= 3) ask(text.trim());
  };

  return (
    <Panel title="Pregunta a la IA sobre este expediente">
      <form onSubmit={submit} className="space-y-3 p-4 text-sm">
        <div className="flex gap-2">
          <input
            aria-label="Tu pregunta"
            maxLength={500}
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="Escribe una pregunta"
            className="min-w-0 flex-1 rounded-md border border-line px-2 py-1.5"
          />
          <Button type="submit" variant="primary" disabled={!!asked || text.trim().length < 3}>
            Preguntar
          </Button>
        </div>
        <div className="flex flex-wrap gap-2">
          {suggestions(c).map((s) => (
            <button
              key={s}
              type="button"
              disabled={!!asked}
              onClick={() => ask(s)}
              className="rounded-md border border-line px-2 py-1 text-xs font-semibold hover:bg-canvas disabled:opacity-60"
            >
              {s}
            </button>
          ))}
        </div>
      </form>
      <div aria-live="polite">
        {asked && <p className="border-t border-line px-4 py-3 text-sm text-muted">Buscando en el expediente: {asked}</p>}
        {error && (
          <p role="alert" className="mx-4 mb-4 rounded-md bg-bad-soft px-3 py-1.5 text-sm text-bad">
            {error}
          </p>
        )}
        {answers.map((a, i) => (
          <Reply key={answers.length - i} a={a} onFocus={onFocus} />
        ))}
      </div>
      <p className="border-t border-line px-4 py-2 text-xs text-muted">
        Solo lee este expediente: no decide ni cambia nada. Cada pregunta se contesta por separado.
      </p>
    </Panel>
  );
}

function Reply({ a, onFocus }: { a: Answer; onFocus: (f: Focus) => void }) {
  return (
    <article aria-label={a.question} className="space-y-2 border-t border-line px-4 py-3 text-sm">
      <h3 className="font-semibold">{a.question}</h3>
      {a.message && <p className={a.outcome === "NOT_FOUND" ? "text-muted" : "text-warn"}>{a.message}</p>}
      <ul className="space-y-2">
        {a.statements.map((s, i) => (
          <li key={i}>
            <p>{s.text}</p>
            <ul className="mt-1 space-y-1">
              {s.quotes.map((q, j) => (
                <li key={j} className="border-l-2 border-line pl-2 text-xs text-muted">
                  {q.place ? (
                    <button
                      type="button"
                      className="font-semibold text-brand underline"
                      onClick={() =>
                        q.place && onFocus({ page: q.place.page, quote: q.place.quote, source: q.place.source })
                      }
                    >
                      {/* Las de los documentos ya llevan la página en el título. */}
                      {q.source.startsWith("H") ? `${q.title}, página ${q.place.page}` : q.title}
                    </button>
                  ) : (
                    <span className="font-semibold">{q.title}</span>
                  )}
                  {/* Si la frase ya es la cita, repetirla no añade nada. */}
                  {q.quote !== s.text && <span>: «{q.quote}»</span>}
                </li>
              ))}
            </ul>
          </li>
        ))}
      </ul>
      {a.dropped > 0 && a.statements.length > 0 && (
        <p className="text-xs text-warn">
          {a.dropped === 1 ? "Se ha quitado 1 frase" : `Se han quitado ${a.dropped} frases`} que el expediente no respalda.
        </p>
      )}
      {a.unread.length > 0 && <p className="text-xs text-warn">No se ha podido leer entero: {a.unread.join(", ")}.</p>}
      <p className="text-xs text-muted">
        {a.simulated
          ? "IA simulada: reconoce palabras de la pregunta y repite lo anotado. Un modelo real redacta la respuesta."
          : `Contesta ${a.step.model}, versión ${a.step.version}. Puede equivocarse: comprueba la cita.`}
      </p>
    </article>
  );
}

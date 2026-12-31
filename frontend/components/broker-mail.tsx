"use client";

import { useState } from "react";
import { KIND, STATUS, eur0 } from "@/lib/format";
import { useAction, useApi, useSession } from "@/lib/session";
import { Button } from "./ui";

interface Mailbox {
  senders: { address: string; name: string }[];
  samples: { name: string; label: string; expected: string; with: string[] }[];
  extras: string[];
  emails: { kind: string; subject: string; body: string }[];
  requests: { case_id: string; sender: string; text: string; labels: string[]; can_complete: boolean; offer: number | null; deductibles?: number[]; changes?: [string, string][] }[];
}

const UPLOAD = "upload";
const COMPLETE = "complete";
const NONE = "none";
const FIELD = "mt-1 w-full rounded-md border border-line bg-surface px-2 py-1.5";

/** Escribe un correo como lo haría un bróker y lo entrega por el canal de ingesta real. */
export function BrokerMail({ onSent }: { onSent: (caseId: string) => void }) {
  const { call, token } = useSession();
  const { busy, run } = useAction();
  const { data, error } = useApi<Mailbox>("/sim/mailbox", 4000);
  const [sender, setSender] = useState("");
  const [attachment, setAttachment] = useState("");
  const [own, setOwn] = useState<File[]>([]);
  const [more, setMore] = useState<string[] | null>(null);
  const [spoofed, setSpoofed] = useState(false);
  const [replyTo, setReplyTo] = useState("");
  const [subject, setSubject] = useState("");
  const [text, setText] = useState("");
  if (error) return <p className="mt-1.5 text-bad">{error}</p>;
  if (!data) return null;

  const request = data.requests.find((r) => r.case_id === replyTo);
  const from = request?.sender ?? (sender || data.senders[0].address);
  // Quien escribe el correo sin elegir un PDF quiere enviar solo el texto.
  const chosen = attachment || (request || subject.trim() || text.trim() ? NONE : data.samples[0].name);
  const sample = data.samples.find((s) => s.name === chosen);
  // Los documentos que acompañan a cada ejemplo van puestos; se pueden quitar.
  const others = chosen === NONE ? [] : (more ?? sample?.with ?? []);
  const attach = (name: string) => {
    setAttachment(name);
    setMore(null);
  };

  const answer = (id: string) => {
    const next = data.requests.find((r) => r.case_id === id);
    setReplyTo(id);
    attach("");
    setSubject("");
    setText(next?.offer ? `Aceptamos la oferta ${next.offer}.` : next ? next.labels.map((l) => `${l}: `).join("\n") : "");
  };

  const example = (kind: string) => {
    const next = data.emails.find((e) => e.kind === kind);
    if (!next) return;
    attach(NONE);
    setSubject(next.subject);
    setText(next.body);
  };

  const pdf = async (name = chosen) => {
    const path = name === COMPLETE ? `complete/${replyTo}.pdf` : `samples/${name}`;
    const r = await fetch(`/api/sim/${path}`, { headers: { authorization: `Bearer ${token}` } });
    if (!r.ok) throw new Error("No se pudo leer el PDF de ejemplo");
    return new File([await r.blob()], name === COMPLETE ? "solicitud_completa.pdf" : name);
  };

  const send = () =>
    run(async () => {
      const files = sample || chosen === COMPLETE ? [await pdf()] : chosen === UPLOAD ? [...own] : [];
      if (!files.length && chosen === UPLOAD) throw new Error("Elige el PDF que quieres subir");
      for (const name of others) files.push(await pdf(name));
      if (!files.length && !text.trim()) throw new Error("Escribe el texto del correo o adjunta un PDF");
      const form = new FormData();
      form.set("sender", from);
      form.set("message_id", crypto.randomUUID());
      form.set("spf", "pass");
      form.set("dkim", "pass");
      form.set("dmarc", spoofed ? "fail" : "pass");
      for (const file of files) form.append("file", file);
      form.set("subject", request ? `RE: ${request.case_id}` : subject);
      form.set("body", text);
      const r = await call<{ case_id: string | null; reason?: string }>("/ingest/email", "POST", form);
      answer("");
      if (!r.case_id) return `Está en «Correos sin asignar». ${r.reason}.`;
      onSent(r.case_id);
    });

  const open = () =>
    run(async () => {
      const url = URL.createObjectURL(await pdf());
      window.open(url, "_blank");
      setTimeout(() => URL.revokeObjectURL(url), 60000);
    });

  return (
    <form
      className="mt-1.5 space-y-2 rounded-md border border-line p-3"
      onSubmit={(e) => {
        e.preventDefault();
        send();
      }}
    >
      {(data.requests.length > 0 || request) && (
        <label className="block">
          <span className="text-muted">Contesta a</span>
          <select value={request ? replyTo : ""} onChange={(e) => answer(e.target.value)} className={FIELD}>
            <option value="">Nada, es un envío nuevo</option>
            {data.requests.map((r) => (
              <option key={r.case_id} value={r.case_id}>
                {[r.case_id, ...(r.offer ? [`oferta ${r.offer}`] : r.labels)].join(" · ")}
              </option>
            ))}
          </select>
        </label>
      )}
      <label className="block">
        <span className="text-muted">De</span>
        <select value={from} disabled={!!request} onChange={(e) => setSender(e.target.value)} className={FIELD}>
          {data.senders.map((s) => (
            <option key={s.address} value={s.address}>
              {s.name}
            </option>
          ))}
        </select>
        <span className="mt-0.5 block text-xs text-muted">{from}</span>
      </label>
      {request && (
        <details className="text-xs">
          <summary className="cursor-pointer font-medium text-brand">Lo que ha recibido el bróker</summary>
          <p className="mt-1 whitespace-pre-line">{request.text}</p>
        </details>
      )}
      {request?.offer && (
        <div className="flex flex-wrap gap-2">
          {[
            ["Acepta", `Aceptamos la oferta ${request.offer}.`],
            ...(request.deductibles ?? []).map((d) => [`Prefiere ${eur0(d)} de franquicia`, `Preferimos la franquicia de ${d} euros.`]),
            ...(request.changes ?? []),
            ["Pone una condición", "Aceptamos, siempre que cubra el robo."],
            ["No la quiere", "No aceptamos la oferta, gracias."],
          ].map(([label, body]) => (
            <button key={label} type="button" className="text-xs font-medium text-brand underline" onClick={() => setText(body)}>
              {label}
            </button>
          ))}
        </div>
      )}
      {!request && (
        <>
          <label className="block">
            <span className="text-muted">Rellenar con un ejemplo</span>
            <select value="" onChange={(e) => example(e.target.value)} className={FIELD}>
              <option value="">Elige el tipo de solicitud</option>
              {data.emails.map((e) => (
                <option key={e.kind} value={e.kind}>
                  {KIND[e.kind]}
                </option>
              ))}
            </select>
          </label>
          <label className="block">
            <span className="text-muted">Asunto</span>
            <input value={subject} onChange={(e) => setSubject(e.target.value)} className={FIELD} />
          </label>
        </>
      )}
      <label className="block">
        <span className="text-muted">Texto del correo</span>
        <textarea rows={request ? 3 : 8} value={text} onChange={(e) => setText(e.target.value)} className={FIELD} />
      </label>
      <label className="block">
        <span className="text-muted">PDF adjunto</span>
        <select value={chosen} onChange={(e) => attach(e.target.value)} className={FIELD}>
          <option value={NONE}>Sin adjunto</option>
          {request?.can_complete && <option value={COMPLETE}>La solicitud completa</option>}
          {data.samples.map((s) => (
            <option key={s.name} value={s.name}>
              {s.name}
            </option>
          ))}
          <option value={UPLOAD}>Subir documentos míos</option>
        </select>
      </label>
      {!request && chosen === NONE && (
        <p className="text-xs text-muted">Una persona confirma los datos antes de decidir. Si contestas a algo sin su referencia, se busca por DNI o NIF y, si hay
          dudas, va a «Correos sin asignar».</p>
      )}
      {!request && chosen !== NONE && text.trim() && (
        <p className="text-xs text-warn">Con un PDF, la solicitud se lee del PDF. El texto del correo no se tiene en cuenta.</p>
      )}
      {sample ? (
        <p className="text-xs text-muted">
          {!request && `La primera vez termina en «${STATUS[sample.expected]?.[0] ?? sample.expected}». `}
          <button type="button" className="font-medium text-brand underline" onClick={() => open()}>
            Ver el PDF
          </button>
        </p>
      ) : chosen !== UPLOAD ? null : (
        <input
          type="file"
          multiple
          accept="application/pdf,image/png,image/jpeg"
          aria-label="Documentos propios"
          onChange={(e) => setOwn([...(e.target.files ?? [])])}
          className="w-full text-xs"
        />
      )}
      {chosen !== NONE && (
        <div className="space-y-1">
          <label className="block">
            <span className="text-muted">Añadir otro documento</span>
            <select
              value=""
              onChange={(e) => e.target.value && setMore([...others, e.target.value])}
              className={FIELD}
            >
              <option value="">Elige uno</option>
              {[...data.extras, ...data.samples.map((s) => s.name)]
                .filter((name) => name !== chosen && !others.includes(name))
                .map((name) => (
                  <option key={name} value={name}>
                    {name}
                  </option>
                ))}
            </select>
          </label>
          <ul aria-label="También adjuntos" className="text-xs">
            {others.map((name) => (
              <li key={name} className="flex items-center justify-between gap-2">
                <span className="min-w-0 break-all">{name}</span>
                <button
                  type="button"
                  aria-label={`Quitar ${name}`}
                  className="font-medium text-brand underline"
                  onClick={() => setMore(others.filter((o) => o !== name))}
                >
                  Quitar
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
      <label className="flex items-center gap-2">
        <input
          type="checkbox"
          checked={spoofed}
          onChange={(e) => setSpoofed(e.target.checked)}
          className="accent-brand"
        />
        Suplantado (falla DMARC)
      </label>
      <Button type="submit" variant="primary" className="w-full" disabled={busy}>
        Enviar correo
      </Button>
    </form>
  );
}

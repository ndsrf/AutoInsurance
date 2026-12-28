"use client";

import { useState } from "react";
import { STATUS } from "@/lib/format";
import { useAction, useApi, useSession } from "@/lib/session";
import { Button } from "./ui";

interface Mailbox {
  senders: { address: string; name: string }[];
  samples: { name: string; label: string; expected: string }[];
  requests: { case_id: string; sender: string; text: string; labels: string[]; can_complete: boolean }[];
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
  const [own, setOwn] = useState<File | null>(null);
  const [spoofed, setSpoofed] = useState(false);
  const [replyTo, setReplyTo] = useState("");
  const [text, setText] = useState("");
  if (error) return <p className="mt-1.5 text-bad">{error}</p>;
  if (!data) return null;

  const request = data.requests.find((r) => r.case_id === replyTo);
  const from = request?.sender ?? (sender || data.senders[0].address);
  const chosen = attachment || (request ? NONE : data.samples[0].name);
  const sample = data.samples.find((s) => s.name === chosen);

  const answer = (id: string) => {
    const next = data.requests.find((r) => r.case_id === id);
    setReplyTo(id);
    setAttachment("");
    setText(next ? next.labels.map((l) => `${l}: `).join("\n") : "");
  };

  const pdf = async () => {
    const path = chosen === COMPLETE ? `complete/${replyTo}.pdf` : `samples/${chosen}`;
    const r = await fetch(`/api/sim/${path}`, { headers: { authorization: `Bearer ${token}` } });
    if (!r.ok) throw new Error("No se pudo leer el PDF de ejemplo");
    return new File([await r.blob()], chosen === COMPLETE ? "solicitud_completa.pdf" : chosen, { type: "application/pdf" });
  };

  const send = () =>
    run(async () => {
      const file = sample || chosen === COMPLETE ? await pdf() : chosen === UPLOAD ? own : null;
      if (!file && !request) throw new Error("Adjunta un PDF");
      const form = new FormData();
      form.set("sender", from);
      form.set("message_id", crypto.randomUUID());
      form.set("spf", "pass");
      form.set("dkim", "pass");
      form.set("dmarc", spoofed ? "fail" : "pass");
      if (file) form.set("file", file);
      if (request) {
        form.set("subject", `RE: ${request.case_id}: necesitamos información`);
        form.set("body", text);
      }
      const r = await call<{ case_id: string }>("/ingest/email", "POST", form);
      if (request) answer("");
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
                {[r.case_id, ...r.labels].join(" · ")}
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
        <>
          <details className="text-xs">
            <summary className="cursor-pointer font-medium text-brand">Lo que ha recibido el bróker</summary>
            <p className="mt-1 whitespace-pre-line">{request.text}</p>
          </details>
          <label className="block">
            <span className="text-muted">Texto del correo</span>
            <textarea rows={3} value={text} onChange={(e) => setText(e.target.value)} className={FIELD} />
          </label>
        </>
      )}
      <label className="block">
        <span className="text-muted">PDF adjunto</span>
        <select value={chosen} onChange={(e) => setAttachment(e.target.value)} className={FIELD}>
          {request && <option value={NONE}>Sin adjunto</option>}
          {request?.can_complete && <option value={COMPLETE}>La solicitud completa</option>}
          {data.samples.map((s) => (
            <option key={s.name} value={s.name}>
              {s.name}
            </option>
          ))}
          <option value={UPLOAD}>Subir un PDF mío</option>
        </select>
      </label>
      {sample ? (
        <p className="text-xs text-muted">
          {!request && `La primera vez termina en «${STATUS[sample.expected]?.[0] ?? sample.expected}». `}
          <button type="button" className="font-medium text-brand underline" onClick={open}>
            Ver el PDF
          </button>
        </p>
      ) : chosen !== UPLOAD ? null : (
        <input
          type="file"
          accept="application/pdf"
          aria-label="PDF propio"
          onChange={(e) => setOwn(e.target.files?.[0] ?? null)}
          className="w-full text-xs"
        />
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

"use client";

import { useState } from "react";
import { STATUS } from "@/lib/format";
import { useAction, useApi, useSession } from "@/lib/session";
import { Button } from "./ui";

interface Mailbox {
  senders: { address: string; name: string }[];
  samples: { name: string; label: string; expected: string }[];
}

const UPLOAD = "upload";
const FIELD = "mt-1 w-full rounded-md border border-line bg-surface px-2 py-1.5";

/** Escribe un correo como lo haría un bróker y lo entrega por el canal de ingesta real. */
export function BrokerMail({ onSent }: { onSent: (caseId: string) => void }) {
  const { call, token } = useSession();
  const { busy, run } = useAction();
  const { data, error } = useApi<Mailbox>("/sim/mailbox", 60000);
  const [sender, setSender] = useState("");
  const [attachment, setAttachment] = useState("");
  const [own, setOwn] = useState<File | null>(null);
  const [spoofed, setSpoofed] = useState(false);
  if (error) return <p className="mt-1.5 text-bad">{error}</p>;
  if (!data) return null;

  const from = sender || data.senders[0].address;
  const chosen = attachment || data.samples[0].name;
  const sample = data.samples.find((s) => s.name === chosen);

  const pdf = async () => {
    const r = await fetch(`/api/sim/samples/${chosen}`, { headers: { authorization: `Bearer ${token}` } });
    if (!r.ok) throw new Error("No se pudo leer el PDF de ejemplo");
    return new File([await r.blob()], chosen, { type: "application/pdf" });
  };

  const send = () =>
    run(async () => {
      const file = sample ? await pdf() : own;
      if (!file) throw new Error("Adjunta un PDF");
      const form = new FormData();
      form.set("sender", from);
      form.set("message_id", crypto.randomUUID());
      form.set("spf", "pass");
      form.set("dkim", "pass");
      form.set("dmarc", spoofed ? "fail" : "pass");
      form.set("file", file);
      const r = await call<{ case_id: string }>("/ingest/email", "POST", form);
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
      <label className="block">
        <span className="text-muted">De</span>
        <select value={from} onChange={(e) => setSender(e.target.value)} className={FIELD}>
          {data.senders.map((s) => (
            <option key={s.address} value={s.address}>
              {s.name}
            </option>
          ))}
        </select>
        <span className="mt-0.5 block text-xs text-muted">{from}</span>
      </label>
      <label className="block">
        <span className="text-muted">PDF adjunto</span>
        <select value={chosen} onChange={(e) => setAttachment(e.target.value)} className={FIELD}>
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
          La primera vez termina en «{STATUS[sample.expected]?.[0] ?? sample.expected}».{" "}
          <button type="button" className="font-medium text-brand underline" onClick={open}>
            Ver el PDF
          </button>
        </p>
      ) : (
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

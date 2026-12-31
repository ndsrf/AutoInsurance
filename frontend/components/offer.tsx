"use client";

import { useState } from "react";
import { OFFER, day, eur, when } from "@/lib/format";
import { useAction, useSession } from "@/lib/session";
import type { CaseDetail, Offer } from "@/lib/types";
import { useCanReview } from "./case";
import { Receipts, billingRows } from "./billing";
import { Badge, Button, Panel } from "./ui";

const MISSING = { CHANGE: "Pide otro cambio", CONDITION: "Pone una condición", QUESTION: "Pregunta" };
const DONE = {
  ACCEPTED: "Aceptación registrada. Se emite la póliza.",
  DECLINED: "Rechazo registrado. Se cierra sin póliza.",
  WITHDRAWN: "Oferta retirada. El expediente vuelve a la cola.",
};
type Answer = keyof typeof DONE;
const RENEWED: Partial<typeof DONE> = {
  ACCEPTED: "Aceptación registrada. Se renueva la póliza.",
  DECLINED: "Rechazo registrado. La póliza no se renueva.",
};

function Terms({ o }: { o: Offer }) {
  return (
    <dl className="grid grid-cols-[minmax(0,1fr)_auto] gap-x-4 gap-y-1">
      {[
        ["Prima anual", eur(o.premium)],
        ["Franquicia", eur(o.deductible)],
        ...o.lines.map(([label, value]) => [label, value.replace(/ EUR$/, " €")]),
        ["Fecha de efecto", day(o.effective_from)],
        ...(o.coverages.length ? [["Coberturas", o.coverages.join(", ")]] : []),
        ...(o.effective_to ? [["Vencimiento", day(o.effective_to)]] : []),
        ...(o.billing ? billingRows(o.billing) : []),
        ["Válida hasta", when(o.valid_until)],
      ].map(([label, value]) => (
        <div key={label} className="contents">
          <dt className="text-muted">{label}</dt>
          <dd className="text-right font-medium">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

function Allowed({ can }: { can: NonNullable<Offer["changeable"]> }) {
  const list = [
    ...(can.dates ? [`Empezar entre el ${day(can.dates[0])} y el ${day(can.dates[1])}`] : []),
    ...(can.payments.length ? [`Pago ${new Intl.ListFormat("es", { type: "disjunction" }).format(can.payments)}`] : []),
    ...can.remove.map((c) => `Quitar la cobertura ${c}`),
    ...can.add.map((c) => `Añadir la cobertura ${c}`),
  ];
  return (
    <div>
      <p className="text-muted">Si pide uno de estos cambios, recibe otra oferta</p>
      <ul>
        {list.map((x) => (
          <li key={x}>{x}</li>
        ))}
      </ul>
    </div>
  );
}

function Reply({ o }: { o: Offer }) {
  if (!o.answer) return null;
  const { quote, points, changes = [] } = o.answer;
  const said = [...(quote ? [{ kind: null, quote }] : []), ...points, ...changes.filter((c) => c.quote !== quote).map((c) => ({ kind: "CHANGE" as const, quote: c.quote }))];
  return (
    <div className="rounded-md bg-canvas px-3 py-2">
      <p className="text-muted">Lo que ha contestado el bróker</p>
      {said.length === 0 && <p>No se ha entendido. Léelo en el documento.</p>}
      {said.map((p, i) => (
        <p key={i}>
          {p.kind && `${MISSING[p.kind]}: `}
          {p.quote ? `«${p.quote}»` : "sin una frase clara, léelo en el documento"}
        </p>
      ))}
    </div>
  );
}

/** El precio que ha recibido el bróker y en qué ha quedado. La póliza se emite con lo que dice la última. */
export function OfferPanel({ c, reload }: { c: CaseDetail; reload: () => void }) {
  const { user, call } = useSession();
  const { busy, run } = useAction();
  const mine = useCanReview(c);
  const [text, setText] = useState("");
  const offers = c.data.offers;
  if (!offers?.length) return null;

  const last = offers[offers.length - 1];
  const [label, tone] = OFFER[last.status];
  const waiting = c.status === "OFFER_SENT";
  // En revisión solo se registra una respuesta si la oferta sigue valiendo tal como salió.
  const stands = c.status === "PENDING_REVIEW" && c.data.review?.offer === last.number;
  const able = waiting ? user.roles.includes("underwriter") : stands && mine;

  const record = (answer: Answer) =>
    run(async () => {
      await call(`/cases/${c.id}/offer`, "POST", { offer: last.number, answer, justification: text });
      setText("");
      setTimeout(reload, 800);
      return (c.kind === "RENEWAL" && RENEWED[answer]) || DONE[answer];
    });

  return (
    <Panel title={`Oferta ${last.number}`} aside={<Badge tone={tone}>{label}</Badge>}>
      <div className="space-y-3 p-4 text-sm">
        <Terms o={last} />
        {last.billing && last.billing.receipts.length > 1 && (
          <details>
            <summary className="cursor-pointer font-medium text-brand">Ver los recibos</summary>
            <div className="mt-1">
              <Receipts b={last.billing} />
            </div>
          </details>
        )}
        {last.status === "SENT" && last.options.length > 0 && (
          <div>
            <p className="text-muted">El bróker también puede elegir</p>
            <ul>
              {last.options.map((q) => (
                <li key={q.deductible} className="flex justify-between gap-4">
                  <span>Franquicia de {eur(q.deductible)}</span>
                  <span className="text-right">
                    {eur(q.premium)} al año{q.total != null && `, ${eur(q.total)} en total`}
                  </span>
                </li>
              ))}
            </ul>
          </div>
        )}
        {last.status === "SENT" && last.changeable && <Allowed can={last.changeable} />}
        <Reply o={last} />
        <details>
          <summary className="cursor-pointer font-medium text-brand">Ver el mensaje enviado</summary>
          <p className="mt-1 whitespace-pre-line">{last.text}</p>
        </details>
        {offers.length > 1 && (
          <details>
            <summary className="cursor-pointer font-medium text-brand">Ofertas anteriores</summary>
            <ul className="mt-1 space-y-1">
              {offers.slice(0, -1).map((o) => (
                <li key={o.number}>
                  {o.number}: {eur(o.premium)} con franquicia de {eur(o.deductible)}. {OFFER[o.status][0]}
                  {o.answer?.quote && `: «${o.answer.quote}»`}
                </li>
              ))}
            </ul>
          </details>
        )}
        {(waiting || stands) && (
          <div className="space-y-2 border-t border-line pt-3">
            <p>
              {waiting
                ? "Se espera la respuesta por correo. Si te la dicen por teléfono, regístrala aquí."
                : "Esta oferta sigue en pie. Si el bróker la acepta tal cual, regístralo."}
            </p>
            {able ? (
              <>
                <label className="block">
                  <span className="text-muted">Cómo lo sabes{waiting && " o por qué la retiras"}</span>
                  <textarea
                    rows={2}
                    value={text}
                    onChange={(e) => setText(e.target.value)}
                    className="mt-1 w-full rounded-md border border-line bg-surface px-2 py-1.5"
                  />
                </label>
                <div className="flex flex-wrap gap-2">
                  <Button variant={waiting ? "plain" : "primary"} disabled={busy || !text.trim()} onClick={() => record("ACCEPTED")}>
                    El bróker acepta
                  </Button>
                  <Button disabled={busy || !text.trim()} onClick={() => record("DECLINED")}>
                    El bróker no la quiere
                  </Button>
                  {waiting && (
                    <Button variant="danger" disabled={busy || !text.trim()} onClick={() => record("WITHDRAWN")}>
                      Retirar la oferta
                    </Button>
                  )}
                </div>
              </>
            ) : (
              <p className="text-muted">Lo registra {waiting ? "una persona de suscripción" : "quien tiene el expediente"}.</p>
            )}
          </div>
        )}
      </div>
    </Panel>
  );
}

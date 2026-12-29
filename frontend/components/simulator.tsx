"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { CHANNEL, KIND, eur, isLine } from "@/lib/format";
import { useAction, useApi, useSession } from "@/lib/session";
import type { Kind } from "@/lib/types";
import { BrokerMail } from "./broker-mail";
import { Button } from "./ui";

interface Scenario {
  id: string;
  kind: Kind;
  label: string;
}

interface Pending {
  signatures: { reference: string; label: string }[];
  transfers: { reference: string; amount: number }[];
}

const GROUPS: { title: string; kinds: Kind[]; href: string; user: string }[] = [
  { title: "Underwriting", kinds: ["PROPERTY", "LIFE", "ENDORSEMENT"], href: "/underwriting", user: "ana.underwriter" },
  { title: "Siniestros", kinds: ["CLAIM"], href: "/operations", user: "laura.claims" },
  { title: "Primas", kinds: ["PREMIUM"], href: "/operations?tab=premiums", user: "david.finance1" },
];

const inGroup = (group: (typeof GROUPS)[number], kind: Kind) => group.kinds.includes(isLine(kind) ? "PROPERTY" : kind);

export function Simulator() {
  const { call, notify, user, active, switchTo } = useSession();
  const { busy, run } = useAction();
  const router = useRouter();
  const scenarios = useApi<Scenario[]>("/sim/scenarios", 60000);
  const pending = useApi<Pending>("/sim/pending");
  const [channel, setChannel] = useState("EMAIL");
  const [forceQa, setForceQa] = useState(false);

  const announce = (text: string, group: (typeof GROUPS)[number]) => {
    const canSee = group.kinds.some((k) => user.kinds.includes(k));
    const sees = active.filter((u) => group.kinds.some((k) => u.kinds.includes(k)));
    const owner = sees.find((u) => u.username === group.user) ?? sees[0];
    const open = {
      label: canSee ? "Ver" : `Ver como ${owner?.name}`,
      run: async () => {
        if (!canSee) await switchTo(owner.username);
        router.push(group.href);
      },
    };
    notify(text, "ok", canSee || owner ? open : undefined);
    pending.reload();
  };

  const launch = (s: Scenario, group: (typeof GROUPS)[number]) =>
    run(async () => {
      const r = await call<{ case_id: string | null }>("/sim/launch", "POST", {
        scenario: s.id,
        channel,
        force_qa: forceQa,
      });
      announce(r.case_id ? `${r.case_id} enviado: ${s.label}` : `PDF en la carpeta SFTP: ${s.label}`, group);
    });

  // El prefijo del expediente dice qué ha reconocido la plataforma en el PDF.
  const mailed = (id: string) =>
    announce(
      `Correo aceptado: ${id}`,
      GROUPS[id.startsWith("CLM") ? 1 : id.startsWith("PRI") ? 2 : 0],
    );

  return (
    <aside aria-label="Simulador Demo" className="shrink-0 border-line bg-surface p-4 text-sm lg:w-80 lg:border-l">
      <h2 className="text-base font-semibold">Simulador Demo</h2>
      <p className="mt-0.5 text-muted">Hace de bróker, firmante y banco.</p>

      <section className="mt-3">
        <h3 className="font-semibold">Correo de un bróker</h3>
        <BrokerMail onSent={mailed} />
      </section>

      <h3 className="mt-4 font-semibold">Casos preparados</h3>
      <div className="mt-1.5 flex flex-wrap items-center gap-x-4 gap-y-2">
        <label className="flex items-center gap-2">
          Canal
          <select
            value={channel}
            onChange={(e) => setChannel(e.target.value)}
            className="rounded-md border border-line bg-surface px-2 py-1"
          >
            {["EMAIL", "SFTP", "API_DOC", "API_JSON"].map((c) => (
              <option key={c} value={c}>
                {CHANNEL[c]}
              </option>
            ))}
          </select>
        </label>
        <label className="flex items-center gap-2">
          <input
            type="checkbox"
            checked={forceQa && channel !== "SFTP"}
            disabled={channel === "SFTP"}
            onChange={(e) => setForceQa(e.target.checked)}
            className="accent-brand"
          />
          Forzar muestra QA
        </label>
      </div>

      {GROUPS.filter((g) => g.kinds.some((k) => user.kinds.includes(k))).map((g) => (
        <section key={g.title} className="mt-3">
          <h4 className="font-medium text-muted">{g.title}</h4>
          <ul className="mt-1.5 divide-y divide-line rounded-md border border-line">
            {scenarios.data
              ?.filter((s) => inGroup(g, s.kind))
              .map((s) => (
                <li key={s.id}>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => launch(s, g)}
                    title={`Enviar como ${KIND[s.kind]} por ${CHANNEL[channel]}`}
                    className="w-full px-3 py-1.5 text-left hover:bg-brand-soft"
                  >
                    {s.label}
                  </button>
                </li>
              ))}
          </ul>
        </section>
      ))}

      {user.kinds.includes("PROPERTY") && (
        <section className="mt-4">
          <h3 className="font-semibold">Firma externa (PAS)</h3>
          <ul className="mt-1.5 max-h-64 divide-y divide-line overflow-y-auto rounded-md border border-line">
            {pending.data?.signatures.length === 0 && <li className="px-3 py-2 text-muted">Nada pendiente de firma.</li>}
            {pending.data?.signatures.map((p) => (
              <li key={p.reference} className="flex items-center justify-between gap-2 px-3 py-1.5">
                <span className="min-w-0">
                  <span className="block font-medium">{p.reference}</span>
                  <span className="block truncate text-xs text-muted">{p.label}</span>
                </span>
                <Button
                  disabled={busy}
                  onClick={() =>
                    run(async () => {
                      await call(`/sim/sign/${p.reference}`, "POST", {});
                      pending.reload();
                      return `${p.reference} firmada en el PAS`;
                    })
                  }
                >
                  Firmar
                </Button>
              </li>
            ))}
          </ul>
        </section>
      )}

      {user.kinds.includes("PAYOUT") && (
        <section className="mt-4">
          <h3 className="font-semibold">Banco</h3>
          <ul className="mt-1.5 divide-y divide-line rounded-md border border-line">
            {pending.data?.transfers.length === 0 && (
              <li className="px-3 py-2 text-muted">Ninguna transferencia en tránsito.</li>
            )}
            {pending.data?.transfers.map((t) => (
              <li key={t.reference} className="flex items-center justify-between gap-2 px-3 py-1.5">
                <span>
                  <span className="block font-medium">{t.reference}</span>
                  <span className="block text-xs text-muted">{eur(t.amount)}</span>
                </span>
                <Button
                  disabled={busy}
                  onClick={() =>
                    run(async () => {
                      await call(`/sim/confirm-transfer/${t.reference}`, "POST");
                      pending.reload();
                      return `Fondos de ${t.reference} confirmados`;
                    })
                  }
                >
                  Confirmar
                </Button>
              </li>
            ))}
          </ul>
          <Button
            className="mt-2 w-full"
            disabled={busy}
            onClick={() =>
              run(async () => {
                await call("/sim/lose-next-bank-response", "POST");
                return "La próxima transferencia se ejecutará, pero su respuesta se perderá";
              })
            }
          >
            Perder la próxima respuesta
          </Button>
        </section>
      )}
    </aside>
  );
}

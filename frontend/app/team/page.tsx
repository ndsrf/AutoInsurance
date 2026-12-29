"use client";

import { useState } from "react";
import { areaLabel, isSenior, limitText, type Member, type Team } from "@/components/team";
import { Badge, Button, Cell, Empty, ErrorNote, PageTitle, Panel, Table } from "@/components/ui";
import { num, parseEur } from "@/lib/format";
import { useAction, useApi, useSession } from "@/lib/session";
import type { Area } from "@/lib/types";

/** Los Ramos configurables van con los suscriptores. */
const GROUPS: { title: string; areas: Area[]; note: string }[] = [
  {
    title: "Suscriptores",
    areas: ["PROPERTY", "LIFE"],
    note:
      "Cada expediente va a la persona disponible con menos carga y con límite suficiente en su ramo. La carga suma la " +
      "dificultad de cada expediente y lo cerca que está su plazo. Quien sale del reparto conserva lo que ya tenía " +
      "hasta que un sénior lo reasigna.",
  },
  {
    title: "Siniestros",
    areas: ["CLAIM"],
    note: "La cola es de todo el equipo. El límite se compara con el importe a pagar, ya descontada la franquicia.",
  },
  {
    title: "Finanzas",
    areas: ["PAYOUT", "PREMIUM"],
    note:
      "La cola es de todo el equipo. Cada una de las dos firmas de un pago necesita límite para el importe entero. En " +
      "un cobro cuenta la mayor cantidad entre la prima y lo recibido.",
  },
];

const input = "mt-1 w-full rounded-md border border-line bg-surface px-2 py-1.5";

export default function TeamTable() {
  const { user, call } = useSession();
  const { busy, run } = useAction();
  const { data, error, reload } = useApi<Team>("/team", 5000);
  const governs = user.roles.includes("ai_governance");

  const toggle = (m: Member) =>
    run(async () => {
      await call(`/team/${m.username}/availability`, "PUT", { available: !m.available });
      await reload();
      return m.available ? `${m.name} ya no recibe expedientes` : `${m.name} vuelve a recibir expedientes`;
    });

  return (
    <div className="min-w-0 space-y-4">
      <div>
        <PageTitle title="Equipo" />
        <p className="max-w-3xl text-sm text-muted">
          Hasta qué importe puede aprobar cada persona. Con 0 no puede hacer nada en esa área. El servidor vuelve a
          comprobar el límite en cada acción.
        </p>
      </div>
      {error && <ErrorNote>{error}</ErrorNote>}
      {!!data?.unassigned && (
        <p className="rounded-md bg-warn-soft px-4 py-2.5 text-sm text-warn">
          {num(data.unassigned)} {data.unassigned === 1 ? "expediente está" : "expedientes están"} sin asignar.
        </p>
      )}
      {!data && !error && <Empty>Cargando…</Empty>}
      {GROUPS.map(({ title, areas: fixed, note }) => {
        const spread = title === "Suscriptores";
        const areas = [...fixed, ...(spread ? (data?.areas.filter((a) => a.line).map((a) => a.area) ?? []) : [])];
        const members = data?.members.filter((m) => areas.some((a) => m.limits[a] !== undefined)) ?? [];
        if (members.length === 0) return null;
        return (
          <Panel key={title} title={title}>
            <Table
              head={["Persona", ...areas.map((a) => areaLabel(data, a)), ...(spread ? ["Expedientes", "Carga", "Reparto"] : [])]}
            >
              {members.map((m) => (
                <tr key={m.username}>
                  <Cell>
                    <span className="font-semibold">{m.name}</span>
                    <span className="block text-xs text-muted">{m.title}</span>
                  </Cell>
                  {areas.map((a) => (
                    <Cell key={a} className={`whitespace-nowrap ${m.limits[a] ? "font-medium" : "text-muted"}`}>
                      {limitText(m.limits[a] ?? 0)}
                    </Cell>
                  ))}
                  {spread && (
                    <>
                      <Cell>{num(m.open_cases)}</Cell>
                      <Cell>{num(m.load)}</Cell>
                      <Cell>
                        <span className="flex flex-wrap items-center gap-2">
                          <Badge tone={m.available ? "ok" : "idle"}>
                            {m.available ? "Disponible" : "No disponible"}
                          </Badge>
                          {(m.username === user.username || isSenior(user)) && (
                            <Button
                              variant="quiet"
                              disabled={busy}
                              aria-label={`${m.available ? "Sacar" : "Volver a incluir"} a ${m.name} del reparto`}
                              onClick={() => toggle(m)}
                            >
                              {m.available ? "Sacar" : "Volver a incluir"}
                            </Button>
                          )}
                        </span>
                      </Cell>
                    </>
                  )}
                </tr>
              ))}
            </Table>
            <p className="border-t border-line px-4 py-2 text-xs text-muted">{note}</p>
          </Panel>
        );
      })}
      {governs ? (
        data && <LimitForm team={data} reload={reload} />
      ) : (
        <p className="text-sm text-muted">Los límites los fija Gobierno IA. Nadie cambia el suyo.</p>
      )}
    </div>
  );
}

function LimitForm({ team, reload }: { team: Team; reload: () => Promise<void> }) {
  const { members } = team;
  const { call } = useSession();
  const { busy, run } = useAction();
  const [who, setWho] = useState(members[0]?.username ?? "");
  const [picked, setPicked] = useState<Area>("PROPERTY");
  const [amount, setAmount] = useState("");
  const [reason, setReason] = useState("");
  const m = members.find((x) => x.username === who);
  const areas = Object.keys(m?.limits ?? {}) as Area[];
  const area = areas.includes(picked) ? picked : areas[0];

  const save = () =>
    run(async () => {
      const limit = parseEur(amount);
      if (!amount.trim() || Number.isNaN(limit) || limit < 0) throw new Error("El límite no es un importe válido");
      await call(`/team/${who}/limits/${area}`, "PUT", { limit, reason });
      setAmount("");
      setReason("");
      await reload();
      return `${m?.name}: ${limitText(limit).toLowerCase()} en ${areaLabel(team, area)}`;
    });

  return (
    <Panel title="Cambiar un límite">
      <form
        aria-label="Cambiar un límite"
        className="grid gap-3 p-4 text-sm sm:grid-cols-2 lg:grid-cols-4"
        onSubmit={(e) => {
          e.preventDefault();
          save();
        }}
      >
        <label>
          <span className="text-muted">Persona</span>
          <select value={who} onChange={(e) => setWho(e.target.value)} className={input}>
            {members.map((x) => (
              <option key={x.username} value={x.username}>
                {x.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          <span className="text-muted">Área</span>
          <select value={area} onChange={(e) => setPicked(e.target.value as Area)} className={input}>
            {areas.map((a) => (
              <option key={a} value={a}>
                {areaLabel(team, a)}
              </option>
            ))}
          </select>
        </label>
        <label>
          <span className="text-muted">Límite (EUR, 0 quita la autorización)</span>
          <input
            required
            inputMode="decimal"
            value={amount}
            onChange={(e) => setAmount(e.target.value)}
            placeholder={m && num(m.limits[area] ?? 0)}
            className={input}
          />
        </label>
        <label>
          <span className="text-muted">Motivo</span>
          <input required value={reason} onChange={(e) => setReason(e.target.value)} className={input} />
        </label>
        <div className="sm:col-span-2 lg:col-span-4">
          <Button type="submit" variant="primary" disabled={busy || !reason.trim()}>
            Guardar límite
          </Button>
        </div>
      </form>
    </Panel>
  );
}

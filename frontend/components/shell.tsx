"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState, type ReactNode } from "react";
import { mayLeave } from "@/lib/guard";
import { SessionProvider, isReadOnly, useApi, useSession } from "@/lib/session";
import { Simulator } from "./simulator";
import { NoAccess } from "./ui";

/** Qué pantallas ve cada persona lo dice el servidor: `backend/aip/security/access.py`. */
const LABEL: Record<string, string> = {
  "/dashboard": "Resumen del área",
  "/underwriting": "Underwriter Workbench",
  "/renewals": "Renovaciones",
  "/operations": "Claims y Finanzas",
  "/mails": "Correos sin asignar",
  "/policies": "Pólizas",
  "/readings": "Lecturas",
  "/governance": "Gobierno IA",
  "/integrations": "Integraciones",
  "/team": "Equipo",
  "/qa": "Inspección aleatoria",
  "/rules": "Reglas",
  "/learning": "Aprendizaje",
  "/alerts": "Alertas",
  "/users": "Usuarios",
};

export function Shell({ children }: { children: ReactNode }) {
  return (
    <SessionProvider>
      <Frame>{children}</Frame>
    </SessionProvider>
  );
}

function Frame({ children }: { children: ReactNode }) {
  const path = usePathname();
  const router = useRouter();
  const { user, active, switchTo, toasts, dismiss } = useSession();
  const [open, setOpen] = useState(true);
  const alerts = useApi<{ status: string }[]>("/alerts", 10000);
  const screen = Object.keys(LABEL).find((href) => path.startsWith(href));
  const allowed = !screen || user.screens.includes(screen);
  const simulates = user.kinds.length > 0;
  const choose = async (username: string) => {
    if (!mayLeave()) return;
    await switchTo(username);
    const next = active.find((u) => u.username === username);
    if (next && screen && !next.screens.includes(screen)) router.push(next.screens[0]);
  };
  const trials = useApi<{ agent_id: string; label: string; model: string }[]>("/governance/trials", 10000);
  const mails = useApi<unknown[]>(user.screens.includes("/mails") ? "/mails" : null, 10000);
  const unseen = alerts.data?.filter((a) => a.status === "OPEN").length ?? 0;
  const count: Record<string, number> = { "/alerts": unseen, "/mails": mails.data?.length ?? 0 };
  return (
    <div className="flex min-h-screen flex-col">
      <header className="sticky top-0 z-20 flex flex-wrap items-center gap-x-6 gap-y-2 bg-brand-dark px-5 py-2.5 text-white">
        <span className="font-semibold">Portal de Seguros</span>
        <nav aria-label="Módulos" className="flex flex-wrap gap-1">
          {user.screens.map((href) => (
            <Link
              key={href}
              href={href}
              onClick={(e) => !mayLeave() && e.preventDefault()}
              aria-current={path.startsWith(href) ? "page" : undefined}
              className={`rounded-md px-3 py-1.5 text-sm font-medium ${
                path.startsWith(href) ? "bg-white text-brand-dark" : "text-white/85 hover:bg-white/10"
              }`}
            >
              {LABEL[href] ?? href}
              {(count[href] ?? 0) > 0 && (
                <span className="ml-1.5 rounded-full bg-bad px-1.5 text-xs font-semibold text-white">{count[href]}</span>
              )}
            </Link>
          ))}
        </nav>
        <div className="flex min-w-0 max-w-full flex-wrap items-center gap-3 sm:ml-auto">
          <label className="flex min-w-0 items-center gap-2 text-sm">
            <span className="text-white/75">Usuario</span>
            <select
              value={user.username}
              onChange={(e) => choose(e.target.value)}
              className="min-w-0 rounded-md bg-white px-2 py-1.5 font-medium text-ink"
            >
              {active.map((u) => (
                <option key={u.username} value={u.username}>
                  {u.name} · {u.title}
                </option>
              ))}
            </select>
          </label>
          {isReadOnly(user) && (
            <span className="rounded bg-white/15 px-2 py-1 text-xs font-semibold">No decide</span>
          )}
          {simulates && (
            <button
              type="button"
              aria-expanded={open}
              onClick={() => setOpen(!open)}
              className="rounded-md border border-white/40 px-3 py-1.5 text-sm font-medium hover:bg-white/10"
            >
              {open ? "Ocultar simulador" : "Simulador"}
            </button>
          )}
        </div>
      </header>
      {!!trials.data?.length && (
        <p role="status" className="bg-warn-soft px-5 py-2 text-sm text-warn">
          <strong>Modo de pruebas.</strong> Lo que lee la IA puede estar mal a propósito:{" "}
          {trials.data.map((t) => `${t.label} usa «${t.model}»`).join(", ")}.
        </p>
      )}
      <div className="flex flex-1 flex-col lg:flex-row">
        <main className="min-w-0 flex-1 p-5">{allowed ? children : <NoAccess screen={screen} />}</main>
        {open && simulates && <Simulator />}
      </div>
      <div aria-live="polite" className="fixed bottom-4 left-4 z-30 flex w-96 max-w-[calc(100vw-2rem)] flex-col gap-2">
        {toasts.map((t) => (
          <div
            key={t.id}
            className={`flex items-start gap-3 rounded-lg px-4 py-3 text-sm text-white shadow-lg ${
              t.tone === "ok" ? "bg-ink" : "bg-bad"
            }`}
          >
            <p className="flex-1">{t.text}</p>
            {t.action && (
              <button
                type="button"
                className="font-semibold underline"
                onClick={() => {
                  t.action?.run();
                  dismiss(t.id);
                }}
              >
                {t.action.label}
              </button>
            )}
            <button type="button" aria-label="Cerrar aviso" onClick={() => dismiss(t.id)}>
              ×
            </button>
          </div>
        ))}
      </div>
    </div>
  );
}

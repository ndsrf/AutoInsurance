"use client";

import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { nameLines } from "./format";
import type { Line, User } from "./types";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
    /** Cada frase por separado, cuando la API da varias. */
    readonly details: string[] = [message],
  ) {
    super(message);
  }
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const r = await fetch(url, init);
  const body = await r.json().catch(() => null);
  if (!r.ok) {
    const detail = body?.detail;
    const list: string[] = Array.isArray(detail)
      ? detail.map((d) => (typeof d === "string" ? d : d.msg))
      : [detail ?? `Error ${r.status}`];
    throw new ApiError(r.status, list.join(". "), list);
  }
  return body as T;
}

export interface Toast {
  id: number;
  text: string;
  tone: "ok" | "bad";
  action?: { label: string; run: () => void };
}

interface Session {
  /** También los borrados: su nombre sale en lo que hicieron. */
  users: User[];
  /** Con quién se puede entrar. */
  active: User[];
  user: User;
  token: string;
  /** Los Ramos que hay o ha habido. */
  lines: Line[];
  switchTo: (username: string) => Promise<void>;
  /** Vuelve a leer los usuarios y renueva la sesión, tras cambiar alguno. */
  refresh: () => Promise<void>;
  call: <T>(path: string, method?: string, body?: unknown) => Promise<T>;
  toasts: Toast[];
  notify: (text: string, tone?: Toast["tone"], action?: Toast["action"]) => void;
  dismiss: (id: number) => void;
}

const Context = createContext<Session | null>(null);
const STORAGE = "aip-user";
const FIRST = "ana.underwriter";

export function SessionProvider({ children }: { children: ReactNode }) {
  const [users, setUsers] = useState<User[]>([]);
  const [login, setLogin] = useState<{ user: User; token: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [lines, setLines] = useState<Line[]>([]);
  const [toasts, setToasts] = useState<Toast[]>([]);
  const next = useRef(1);

  const switchTo = useCallback(async (username: string) => {
    const r = await request<{ access_token: string; user: User }>("/auth/login", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ username }),
    });
    localStorage.setItem(STORAGE, username);
    setLogin({ user: r.user, token: r.access_token });
  }, []);

  /** Entra con esa persona o, si ya no está, con otra. */
  const enter = useCallback(
    async (wanted: string) => {
      const found = await request<User[]>("/auth/users");
      setUsers(found);
      const active = found.filter((u) => !u.deleted_at);
      const next = [wanted, FIRST].find((name) => active.some((u) => u.username === name)) ?? active[0]?.username;
      if (next) await switchTo(next);
    },
    [switchTo],
  );

  useEffect(() => {
    enter(localStorage.getItem(STORAGE) ?? FIRST).catch(() =>
      setError("El servicio de identidad no responde. Comprueba que todos los contenedores están arrancados."),
    );
  }, [enter]);

  const token = login?.token;
  const username = login?.user.username;
  const call = useCallback(
    async <T,>(path: string, method = "GET", body?: unknown): Promise<T> => {
      try {
        return await request<T>(`/api${path}`, {
          method,
          headers: {
            authorization: `Bearer ${token}`,
            ...(body === undefined || body instanceof FormData ? {} : { "content-type": "application/json" }),
          },
          body: body === undefined || body instanceof FormData ? body : JSON.stringify(body),
        });
      } catch (e) {
        // La sesión caduca a las 8 horas: se renueva sola. Si han borrado al usuario, se entra con otro.
        if (e instanceof ApiError && e.status === 401 && username) await enter(username);
        throw e;
      }
    },
    [token, username, enter],
  );

  // Una versión de reglas nueva puede traer un Ramo: se vuelve a mirar cada minuto.
  useEffect(() => {
    if (!token) return;
    const load = async () => {
      const found = await call<Line[]>("/lines").catch(() => null);
      if (!found) return;
      nameLines(found);
      setLines((old) => (JSON.stringify(old) === JSON.stringify(found) ? old : found));
    };
    load();
    const timer = setInterval(load, 60000);
    return () => clearInterval(timer);
  }, [token, call]);

  const dismiss = useCallback((id: number) => setToasts((t) => t.filter((x) => x.id !== id)), []);
  const notify = useCallback<Session["notify"]>(
    (text, tone = "ok", action) => {
      const id = next.current++;
      setToasts((t) => [...t.slice(-2), { id, text, tone, action }]);
      setTimeout(() => dismiss(id), action ? 12000 : 6000);
    },
    [dismiss],
  );

  if (!login)
    return (
      <p role="status" className="p-10 text-muted">
        {error ?? "Iniciando sesión…"}
      </p>
    );
  return (
    <Context.Provider
      value={{
        users,
        active: users.filter((u) => !u.deleted_at),
        user: login.user,
        token: login.token,
        lines,
        switchTo,
        refresh: () => enter(login.user.username),
        call,
        toasts,
        notify,
        dismiss,
      }}
    >
      {children}
    </Context.Provider>
  );
}

/** Las solicitudes de cualquier Ramo las ve suscripción, que es quien lleva los Suplementos. */
export const opensLines = (user: User) => user.kinds.includes("ENDORSEMENT");

/** Lo que puede abrir como Expediente nuevo. */
export const canStart = (user: User, lines: Line[]) => [
  ...(opensLines(user) ? lines.filter((l) => l.active).map((l) => l.kind) : []),
  ...user.kinds.filter((k) => k !== "PAYOUT" && k !== "RENEWAL"),
];

/** El superusuario lo ve todo, pero el servidor solo le deja cambiar usuarios. */
export const isReadOnly = (user: User) => user.roles.includes("superuser");

export function useSession(): Session {
  const s = useContext(Context);
  if (!s) throw new Error("useSession fuera de SessionProvider");
  return s;
}

/** Consulta periódica. Con `path` nulo no pide nada. */
export function useApi<T>(path: string | null, every = 2500) {
  const { call, user } = useSession();
  // Con el usuario en la clave, al cambiar de persona no queda en pantalla lo que veía la anterior.
  const key = `${user.username} ${path}`;
  const [state, setState] = useState<{ key: string; data?: T; error?: string }>({ key });
  const latest = useRef(0);

  const reload = useCallback(async () => {
    if (!path) return;
    const ticket = ++latest.current;
    try {
      const data = await call<T>(path);
      if (ticket === latest.current) setState({ key, data });
    } catch (e) {
      if (ticket === latest.current)
        setState((s) => ({ key, data: s.key === key ? s.data : undefined, error: (e as Error).message }));
    }
  }, [path, key, call]);

  useEffect(() => {
    reload();
    const timer = setInterval(() => document.visibilityState === "visible" && reload(), every);
    return () => {
      clearInterval(timer);
      latest.current++;
    };
  }, [reload, every]);

  const current = state.key === key;
  return { data: current ? state.data : undefined, error: current ? state.error : undefined, reload };
}

/** Ejecuta una acción, bloquea dobles clics y muestra el resultado. */
export function useAction() {
  const { notify } = useSession();
  const [busy, setBusy] = useState(false);
  const run = useCallback(
    async (fn: () => Promise<string | void>) => {
      setBusy(true);
      try {
        const text = await fn();
        if (text) notify(text);
        return true;
      } catch (e) {
        notify((e as Error).message, "bad");
        return false;
      } finally {
        setBusy(false);
      }
    },
    [notify],
  );
  return { busy, run };
}

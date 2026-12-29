"use client";

import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import type { User } from "./types";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const r = await fetch(url, init);
  const body = await r.json().catch(() => null);
  if (!r.ok) {
    const detail = body?.detail;
    const text = Array.isArray(detail)
      ? detail.map((d) => (typeof d === "string" ? d : d.msg)).join(". ")
      : (detail ?? `Error ${r.status}`);
    throw new ApiError(r.status, text);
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
  users: User[];
  user: User;
  token: string;
  switchTo: (username: string) => Promise<void>;
  call: <T>(path: string, method?: string, body?: unknown) => Promise<T>;
  toasts: Toast[];
  notify: (text: string, tone?: Toast["tone"], action?: Toast["action"]) => void;
  dismiss: (id: number) => void;
}

const Context = createContext<Session | null>(null);
const STORAGE = "aip-user";

export function SessionProvider({ children }: { children: ReactNode }) {
  const [users, setUsers] = useState<User[]>([]);
  const [login, setLogin] = useState<{ user: User; token: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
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

  useEffect(() => {
    (async () => {
      try {
        setUsers(await request<User[]>("/auth/users"));
        await switchTo(localStorage.getItem(STORAGE) ?? "ana.underwriter").catch(() => switchTo("ana.underwriter"));
      } catch {
        setError("El servicio de identidad no responde. Comprueba que todos los contenedores están arrancados.");
      }
    })();
  }, [switchTo]);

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
        // La sesión caduca a las 8 horas: se renueva sola.
        if (e instanceof ApiError && e.status === 401 && username) await switchTo(username);
        throw e;
      }
    },
    [token, username, switchTo],
  );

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
    <Context.Provider value={{ users, user: login.user, token: login.token, switchTo, call, toasts, notify, dismiss }}>
      {children}
    </Context.Provider>
  );
}

/** El superusuario lo ve todo, pero el servidor le rechaza cualquier cambio. */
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

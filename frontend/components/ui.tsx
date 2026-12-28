"use client";

import type { ButtonHTMLAttributes, ReactNode } from "react";
import { STATUS, type Tone } from "@/lib/format";
import { useSession } from "@/lib/session";

const TONES: Record<Tone, string> = {
  ok: "bg-ok-soft text-ok",
  warn: "bg-warn-soft text-warn",
  bad: "bg-bad-soft text-bad",
  info: "bg-brand-soft text-brand",
  idle: "bg-canvas text-muted",
};

export function Badge({ tone = "idle", children }: { tone?: Tone; children: ReactNode }) {
  return (
    <span className={`inline-block rounded px-2 py-0.5 text-xs font-semibold whitespace-nowrap ${TONES[tone]}`}>
      {children}
    </span>
  );
}

export function StatusBadge({ status }: { status: string }) {
  const [label, tone] = STATUS[status] ?? [status, "idle" as Tone];
  return <Badge tone={tone}>{label}</Badge>;
}

const VARIANTS = {
  primary: "bg-brand text-white hover:bg-brand-dark",
  plain: "border border-line bg-surface hover:bg-canvas",
  danger: "bg-bad text-white hover:brightness-90",
  quiet: "text-brand underline-offset-2 hover:underline px-0!",
};

export function Button({
  variant = "plain",
  className = "",
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: keyof typeof VARIANTS }) {
  return (
    <button
      type="button"
      className={`rounded-md px-3 py-1.5 text-sm font-semibold transition-colors ${VARIANTS[variant]} ${className}`}
      {...props}
    />
  );
}

export function Panel({
  title,
  aside,
  children,
  className = "",
}: {
  title?: ReactNode;
  aside?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={`rounded-lg border border-line bg-surface ${className}`}>
      {title && (
        <header className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-4 py-2.5">
          <h2 className="font-semibold">{title}</h2>
          {aside}
        </header>
      )}
      {children}
    </section>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="px-4 py-8 text-center text-sm text-muted">{children}</p>;
}

export function ErrorNote({ children }: { children: ReactNode }) {
  return (
    <p role="alert" className="m-4 rounded-md bg-bad-soft px-3 py-2 text-sm text-bad">
      {children}
    </p>
  );
}

export function Tabs<T extends string>({
  value,
  onChange,
  options,
}: {
  value: T;
  onChange: (v: T) => void;
  options: { id: T; label: string; count?: number }[];
}) {
  return (
    <div role="tablist" className="flex flex-wrap gap-1 border-b border-line">
      {options.map((o) => (
        <button
          key={o.id}
          role="tab"
          type="button"
          aria-selected={o.id === value}
          onClick={() => onChange(o.id)}
          className={`-mb-px border-b-2 px-3 py-2 text-sm font-semibold ${
            o.id === value ? "border-brand text-brand" : "border-transparent text-muted hover:text-ink"
          }`}
        >
          {o.label}
          {o.count ? <span className="ml-1.5 rounded bg-warn-soft px-1.5 text-xs text-warn">{o.count}</span> : null}
        </button>
      ))}
    </div>
  );
}

export function Stat({
  label,
  value,
  hint,
  tone,
}: {
  label: string;
  value: ReactNode;
  hint?: ReactNode;
  tone?: "ok" | "bad";
}) {
  return (
    <div className="rounded-lg border border-line bg-surface px-4 py-3">
      <p className="text-sm text-muted">{label}</p>
      <p className={`mt-0.5 text-2xl font-semibold ${tone === "bad" ? "text-bad" : ""}`}>{value}</p>
      {hint && <p className={`mt-0.5 text-xs ${tone === "bad" ? "text-bad" : "text-muted"}`}>{hint}</p>}
    </div>
  );
}

export function Table({ head, children }: { head: string[]; children: ReactNode }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <thead>
          <tr className="border-b border-line text-muted">
            {head.map((h, i) => (
              <th key={i} scope="col" className="px-4 py-2 font-medium whitespace-nowrap">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-line">{children}</tbody>
      </table>
    </div>
  );
}

export const Cell = ({ children, className = "" }: { children?: ReactNode; className?: string }) => (
  <td className={`px-4 py-2.5 align-top ${className}`}>{children}</td>
);

export function PageTitle({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
      <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
      {children}
    </div>
  );
}

/** Si el rol no llega, ofrece cambiar a quien sí puede. */
export function RoleGate({ roles, children }: { roles: string[]; children: ReactNode }) {
  const { user, users, switchTo } = useSession();
  if (roles.some((r) => user.roles.includes(r))) return children;
  return (
    <Panel className="mx-auto mt-10 max-w-lg p-6">
      <h1 className="text-lg font-semibold">{user.name} no tiene acceso a este módulo</h1>
      <p className="mt-1 text-sm text-muted">El servidor aplica los permisos según el rol. Entra como:</p>
      <div className="mt-4 flex flex-wrap gap-2">
        {users
          .filter((u) => u.roles.some((r) => roles.includes(r)))
          .map((u) => (
            <Button key={u.username} onClick={() => switchTo(u.username)}>
              {u.name}, {u.title}
            </Button>
          ))}
      </div>
    </Panel>
  );
}

"use client";

import { useEffect, useRef, useState, type InputHTMLAttributes, type ReactNode } from "react";
import { parseEur } from "@/lib/format";
import { Button } from "../ui";
import { decimal } from "./model";

export const INPUT = "w-full min-w-0 rounded-md border border-line bg-surface px-2 py-1.5 text-sm";

export function Labelled({ label, hint, className = "", children }: { label: string; hint?: string; className?: string; children: ReactNode }) {
  return (
    <label className={`block min-w-0 text-sm ${className}`}>
      <span className="text-muted">{label}</span>
      <span className="mt-1 block">{children}</span>
      {hint && <span className="mt-0.5 block text-xs text-muted">{hint}</span>}
    </label>
  );
}

const read = (text: string) => {
  const t = text.trim();
  if (!t) return null;
  // «0.900» es un decimal, no novecientos.
  return /^-?0\./.test(t) ? Number(t) : parseEur(t);
};

type Attributes = Omit<InputHTMLAttributes<HTMLInputElement>, "value" | "onChange">;

/** Admite coma decimal. Guarda el texto tal como se escribe mientras signifique el mismo número. */
export function NumberInput({
  value,
  onChange,
  className = "",
  ...props
}: Attributes & { value: number | null; onChange: (v: number | null) => void }) {
  const [text, setText] = useState(() => (value == null ? "" : decimal(value)));
  const ref = useRef<HTMLInputElement>(null);
  const parsed = read(text);
  const invalid = parsed !== null && Number.isNaN(parsed);
  const shown = invalid || parsed === value ? text : value == null ? "" : decimal(value);
  useEffect(() => {
    ref.current?.setCustomValidity(invalid ? "Escribe un número" : "");
  }, [invalid]);
  return (
    <input
      ref={ref}
      inputMode="decimal"
      value={shown}
      aria-invalid={invalid || undefined}
      className={`${INPUT} ${className}`}
      onChange={(e) => {
        setText(e.target.value);
        const next = read(e.target.value);
        onChange(next !== null && Number.isNaN(next) ? null : next);
      }}
      {...props}
    />
  );
}

const split = (text: string) =>
  text
    .split(",")
    .map((x) => x.trim())
    .filter(Boolean);

/** Lista separada por comas. */
export function ListInput({
  value,
  onChange,
  className = "",
  ...props
}: Attributes & { value: string[]; onChange: (v: string[]) => void }) {
  const [text, setText] = useState(() => value.join(", "));
  const shown = JSON.stringify(split(text)) === JSON.stringify(value) ? text : value.join(", ");
  return (
    <input
      value={shown}
      className={`${INPUT} ${className}`}
      onChange={(e) => {
        setText(e.target.value);
        onChange(split(e.target.value));
      }}
      {...props}
    />
  );
}

/** Subir, bajar y quitar el elemento `index` de una lista. */
export function Order({
  what,
  index,
  total,
  onMove,
  onRemove,
}: {
  what: string;
  index: number;
  total: number;
  onMove?: (by: number) => void;
  onRemove: () => void;
}) {
  return (
    <span className="flex shrink-0 gap-1">
      {onMove && (
        <>
          <Button aria-label={`Subir ${what} ${index + 1}`} disabled={index === 0} onClick={() => onMove(-1)}>
            ↑
          </Button>
          <Button aria-label={`Bajar ${what} ${index + 1}`} disabled={index === total - 1} onClick={() => onMove(1)}>
            ↓
          </Button>
        </>
      )}
      <Button aria-label={`Quitar ${what} ${index + 1}`} onClick={onRemove}>
        Quitar
      </Button>
    </span>
  );
}

/** Todas las frases con las que la API rechaza algo. Recibe el foco al aparecer. */
export function Problems({ list }: { list: string[] }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (list.length) ref.current?.focus();
  }, [list]);
  if (!list.length) return null;
  return (
    <div ref={ref} tabIndex={-1} role="alert" className="rounded-md bg-bad-soft px-3 py-2 text-sm text-bad">
      <p className="font-semibold">No se puede usar así:</p>
      <ul className="list-disc pl-5 break-words">
        {list.map((x) => (
          <li key={x}>{x}</li>
        ))}
      </ul>
    </div>
  );
}

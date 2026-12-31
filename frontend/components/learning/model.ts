import type { Tone } from "@/lib/format";
import type { Kind } from "@/lib/types";

export type Cause = "MISREAD" | "CHANGED" | "WRONG_DOCUMENT";
export const CAUSE: Record<Cause, string> = {
  MISREAD: "La IA lo leyó mal",
  CHANGED: "El dato ha cambiado",
  WRONG_DOCUMENT: "Era otro documento",
};

export interface Exam {
  cases: number;
  before: number;
  after: number;
  spoilt: number[];
  why: string | null;
  passed: boolean;
  results: { id: number; before: boolean; after: boolean }[];
  studied: number;
  lost: number;
}

export interface Correction {
  id: number;
  kind: Kind;
  field: string;
  label: string;
  broker_id: string;
  cause: Cause | null;
  obstacle: string | null;
  teaches: boolean;
  studied: boolean;
  read_phrase: string;
  right_phrase: string;
  by: string;
  at: string;
  /** Solo si quien mira puede abrir el Expediente. */
  case_id?: string;
  read?: unknown;
  right?: unknown;
}

export interface Draft {
  where: "rules" | "agents";
  version: string;
  base: string;
  status: "draft" | "trial" | "shadow" | "scheduled" | "active" | "retired";
  author: string;
  needs: string[];
  stale: boolean;
  blocker: string | null;
  passed: boolean | null;
  exam: Exam | null;
}

export interface Rate {
  read: number;
  corrected: number;
}

export type Status = "COLLECTING" | "READY" | "PROPOSED" | "LIVE" | "REVERTED" | "DISMISSED";

export interface Group {
  id: number;
  kind: Kind;
  field: string;
  label: string;
  agent_id: string;
  title: string;
  status: Status;
  missing: string | null;
  in_rules: boolean;
  change: { part: keyof typeof PART; texts: string[]; why: string } | null;
  problem: string | null;
  proposed_by: string | null;
  draft: Draft | null;
  since: string | null;
  before: Rate | null;
  after: Rate | null;
  effect: keyof typeof EFFECT | null;
  dismissed_reason: string | null;
  corrections: Correction[];
}

export interface Overview {
  minimum: number;
  people: number;
  enough_after: number;
  simulated: boolean;
  groups: Group[];
  ungrouped: Correction[];
}

export const STATUS: Record<Status, [string, Tone]> = {
  COLLECTING: ["Faltan ejemplos", "idle"],
  READY: ["Se puede pedir una propuesta", "info"],
  PROPOSED: ["Propuesta sin aprobar", "warn"],
  LIVE: ["Cambio en vigor", "ok"],
  REVERTED: ["Cambio quitado", "idle"],
  DISMISSED: ["Descartado", "idle"],
};

export const PART = {
  tambien_aparece_como: "El dato también aparece como",
  no_confundir_con: "No confundirlo con",
  como_leerlo: "Cómo leerlo",
  prompt: "Frase nueva en el prompt del agente",
  nada: "Sin cambio",
};

export const EFFECT = {
  WAITING: "Todavía es pronto para saber si ha servido.",
  BETTER: "El dato se corrige menos que antes.",
  SAME: "El dato se corrige igual que antes.",
  WORSE: "El dato se corrige más que antes. Conviene quitar este cambio.",
};

import { eur, num } from "@/lib/format";
import type { User } from "@/lib/types";

/** La forma del paquete de reglas, con los nombres de `backend/aip/rulebook.py`. */
export type SectionKey = "property" | "life" | "suplementos" | "siniestros" | "pagos" | "primas";
export type Then = "rechazar" | "revisar" | "siu";
export type Outcome = "aprobar" | Then;
export type FactType = "texto" | "numero" | "dinero" | "proporcion" | "si_no" | "opcion";
export type Operator = "<" | "<=" | ">" | ">=" | "=" | "!=" | "contiene" | "en";
export type Scalar = boolean | number | string;

export interface Condition {
  dato: string;
  op: Operator;
  valor: Scalar | string[] | null;
}
export interface Rule {
  id: string;
  si: Condition[];
  si_alguna: Condition[];
  entonces: Then;
  motivo: string;
}
export interface OwnField {
  id: string;
  etiqueta: string;
  tipo: Exclude<FactType, "proporcion">;
  valores: string[];
  pregunta: string;
  solo_si: Condition[];
  si_falta: "pedir" | "revisar" | "recargo";
  /** Añadido en esta edición: su id sigue a la etiqueta. No se envía. */
  _new?: boolean;
}
export interface Named {
  es: string;
  vale: number | null;
}
export interface Band {
  menor_que: number | null;
  vale: number | null;
}
export interface Step {
  nombre: string;
  fijo: number | null;
  tasa_por_mil: string | null;
  factor: string | null;
  valores: Named[] | null;
  tramos: Band[] | null;
  por_cada_uno: number | null;
  resto: number | null;
  si_no_consta: number | null;
  decimales: number | null;
}
export interface Price {
  base: string;
  pasos: Step[];
  prima_minima: number | null;
  recargo_por_cobertura: number | null;
  perfil: { medio_desde: number | null; alto_desde: number | null };
}
export interface Example {
  id: string;
  titulo: string;
  datos: Record<string, Scalar>;
  esperado: { decision: Outcome; prima: number | null };
}
export type Terms = Record<string, number | string[] | { tipo: string; cobertura: string }[] | null>;
export interface Section {
  criterios: Rule[];
  pruebas: { casos: Example[]; documentos: Record<string, Outcome> };
  condiciones: Terms;
  campos?: OwnField[];
  prima?: Price;
}
export type Content = { formato: number; compania: string; nombre: string } & Record<SectionKey, Section>;

export interface Fact {
  name: string;
  label: string;
  type: FactType;
  options: string[];
  may_miss: boolean;
  own: boolean;
}
export interface SectionInfo {
  key: SectionKey;
  label: string;
  approver: keyof typeof APPROVER_LABEL;
  kind: string;
  actions: Then[];
  base: string | null;
  facts: Fact[];
}
export type VersionStatus = "draft" | "scheduled" | "active" | "retired";
export interface Approval {
  sub: string;
  name: string;
  at: string;
  sections: SectionKey[];
  effective_at: string | null;
}
export interface Version {
  version: string;
  number: number;
  status: VersionStatus;
  notes: string;
  origin: { type: string; of?: string; file?: string; editors?: string[] };
  created_by: string;
  created_at: string;
  approvals: Approval[];
  effective_at: string | null;
  passed: boolean | null;
  changed?: SectionKey[];
  needs?: SectionKey[];
  open_cases?: number;
}
export interface Trial {
  id: string;
  section: SectionKey;
  title: string;
  expected: Outcome;
  got: Outcome;
  premium_expected: number | null;
  premium: number | null;
  reasons: string[];
  ok: boolean;
}
export interface Evaluation {
  compared_with: string;
  own: Trial[];
  untried: string[];
  documents: {
    id: string;
    title: string;
    kind: string;
    expected: string;
    before: string;
    after: string;
    ok: boolean;
    premium_before: number | null;
    premium_after: number | null;
  }[];
  route_accuracy: number;
  unsafe_approvals: string[];
  passed: boolean;
  impact: {
    kinds: { kind: string; seen: number; changed: number; premium_before: number; premium_after: number }[];
    changed: {
      id: string;
      kind: string;
      open: boolean;
      before: string;
      after: string;
      premium_before: number | null;
      premium_after: number | null;
    }[];
    skipped: number;
  };
}
export interface FullVersion extends Version {
  content: Content;
  evaluation: Evaluation | null;
  blocker: string | null;
}
export interface Catalogue {
  company: { id: string; name: string };
  active: string;
  sections: SectionInfo[];
  versions: Version[];
}

export const SECTION_KEYS: SectionKey[] = ["property", "life", "suplementos", "siniestros", "pagos", "primas"];
export const STATUS_LABEL = {
  draft: ["Borrador", "idle"],
  scheduled: ["Programada", "info"],
  active: ["En vigor", "ok"],
  retired: ["Retirada", "idle"],
} as const;
export const ORIGIN: Record<string, string> = {
  portal: "Portal",
  ficheros: "Ficheros",
  manual: "Manual",
  vuelta: "Vuelta atrás",
  inicial: "Inicial",
};
export const originText = (o: Version["origin"]) =>
  o.type === "vuelta" ? `Vuelta a ${o.of}` : (ORIGIN[o.type] ?? o.type) + (o.file ? `: ${o.file}` : "");

export const canEditRules = (user: User) =>
  !user.roles.includes("superuser") && user.roles.some((r) => r in APPROVER_LABEL || r === "ai_governance");
export const APPROVER_LABEL = {
  senior_underwriter: "suscripción sénior",
  senior_claims: "siniestros sénior",
  senior_finance: "Finanzas sénior",
};

export const THEN: Record<Outcome, string> = {
  aprobar: "aprobar",
  revisar: "que lo mire una persona",
  rechazar: "rechazar",
  siu: "derivar a SIU",
};
export const DECISION: Record<Outcome, string> = {
  aprobar: "Aprobar",
  revisar: "Revisión humana",
  rechazar: "Rechazar",
  siu: "SIU",
};
export const OPERATOR: Record<Operator, string> = {
  "<": "es menor que",
  "<=": "es como mucho",
  ">": "es mayor que",
  ">=": "es al menos",
  "=": "es",
  "!=": "no es",
  contiene: "contiene",
  en: "es una de",
};
const NUMERIC: Operator[] = ["<", "<=", ">", ">=", "=", "!="];
export const OPERATORS_FOR: Record<FactType, Operator[]> = {
  texto: ["contiene"],
  numero: NUMERIC,
  dinero: NUMERIC,
  proporcion: ["<", "<=", ">", ">="],
  si_no: ["="],
  opcion: ["=", "!=", "en"],
};
export const isNumeric = (t: FactType) => t === "numero" || t === "dinero" || t === "proporcion";
export const TYPE_LABEL: Record<OwnField["tipo"], string> = {
  texto: "Texto",
  numero: "Número",
  dinero: "Importe",
  si_no: "Sí o no",
  opcion: "Opciones",
};
export const MISSING: Record<OwnField["si_falta"], string> = {
  pedir: "Pedirlo al bróker",
  revisar: "Que lo mire una persona",
  recargo: "Cobrar el recargo",
};

/** Cada condición obligatoria, con lo que significa en su sección. */
export function termLabel(section: SectionKey, key: string): string {
  if (key === "automatico_hasta")
    return {
      property: "Suma asegurada que se puede aprobar sin una persona (EUR)",
      life: "Capital que se puede aprobar sin una persona (EUR)",
      suplementos: "Nueva suma asegurada que se puede aprobar sin una persona (EUR)",
      siniestros: "Importe a pagar que se puede aprobar sin una persona (EUR)",
      pagos: "Pago que sale sin firmas (EUR)",
      primas: "Importe automático (EUR)",
    }[section];
  return (
    {
      dos_firmas_por_encima_de: "Dos firmas por encima de (EUR)",
      coberturas: "Coberturas",
      franquicia: "Franquicia (EUR)",
      tope_diario: "Tope diario de pagos automáticos (EUR)",
      tolerancia: "Tolerancia de descuadre (EUR)",
      cobertura_por_tipo: "Cobertura que corresponde a cada tipo de siniestro",
    }[key] ?? key
  );
}

/** Los datos del producto más los propios que se están escribiendo. */
export function factsOf(info: SectionInfo, section: Section): Fact[] {
  const own = (section.campos ?? [])
    .filter((f) => f.id && f.etiqueta.trim())
    .map((f) => ({
      name: f.id,
      label: f.etiqueta,
      type: f.tipo,
      options: f.valores,
      may_miss: f.si_falta !== "pedir",
      own: true,
    }));
  return [...info.facts.filter((f) => !f.own), ...own];
}

export const amount = (v: number | null) => (v == null ? "–" : num(v));
export const decimal = (v: number | null) =>
  v == null ? "–" : v.toLocaleString("es-ES", { maximumFractionDigits: 10, useGrouping: "min2" });
export const premiumText = (v: number | null) => (v == null ? "Sin calcular" : eur(v));

export function valueText(c: Condition, fact?: Fact): string {
  const v = c.valor;
  if (v == null) return "…";
  if (Array.isArray(v)) return v.join(", ") || "…";
  if (typeof v === "boolean") return v ? "sí" : "no";
  if (typeof v === "number") return fact?.type === "dinero" ? eur(v) : decimal(v);
  return v;
}

export const conditionText = (c: Condition, facts: Fact[]) => {
  const fact = facts.find((f) => f.name === c.dato);
  return `${fact?.label ?? c.dato} ${OPERATOR[c.op] ?? c.op} ${valueText(c, fact)}`;
};

export function whenText(all: Condition[], any: Condition[], facts: Fact[]): string {
  const a = all.map((c) => conditionText(c, facts)).join(" y ");
  const o = any.map((c) => conditionText(c, facts)).join(" o ");
  if (a && o) return `${a}, y además ${any.length > 1 ? `(${o})` : o}`;
  return a || o || "…";
}

export const ruleText = (r: Rule, facts: Fact[]) => `Si ${whenText(r.si, r.si_alguna, facts)}: ${THEN[r.entonces]}.`;

export function slug(text: string, separator: "-" | "_", max: number): string {
  return text
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, separator)
    .slice(0, max)
    .replace(new RegExp(`^${separator}+|${separator}+$`, "g"), "");
}

export function unique(base: string, taken: Set<string>, separator: "-" | "_"): string {
  let id = base;
  for (let n = 2; taken.has(id); n++) id = `${base}${separator}${n}`;
  return id;
}

/** Lo que se envía: los ids que faltan se generan aquí y las marcas internas se quitan. */
export function clean(content: Content): Content {
  const out = structuredClone(content);
  for (const key of SECTION_KEYS) {
    const s = out[key];
    const named = <T extends { id: string }>(items: T[], text: (x: T) => string, fallback: string) => {
      const taken = new Set(items.map((x) => x.id).filter(Boolean));
      for (const x of items)
        if (!x.id) {
          x.id = unique(slug(text(x), "-", 56) || fallback, taken, "-");
          taken.add(x.id);
        }
    };
    named(s.criterios, (r) => r.motivo.replace(/\{\w*\}/g, ""), "criterio");
    named(s.pruebas.casos, (c) => c.titulo, "caso");
    for (const f of s.campos ?? []) delete f._new;
  }
  return out;
}

/** Cambia el nombre de un dato en todo lo que lo usa dentro de su sección. */
export function renameFact(s: Section, from: string, to: string) {
  if (!from || !to || from === to) return;
  const conditions = [
    ...s.criterios.flatMap((r) => [...r.si, ...r.si_alguna]),
    ...(s.campos ?? []).flatMap((f) => f.solo_si),
  ];
  for (const c of conditions) if (c.dato === from) c.dato = to;
  for (const r of s.criterios) r.motivo = r.motivo.replaceAll(`{${from}}`, `{${to}}`);
  for (const p of s.prima?.pasos ?? []) {
    if (p.tasa_por_mil === from) p.tasa_por_mil = to;
    if (p.factor === from) p.factor = to;
  }
  for (const c of s.pruebas.casos)
    if (from in c.datos) {
      c.datos[to] = c.datos[from];
      delete c.datos[from];
    }
}

export function move<T>(items: T[], from: number, by: number) {
  const [item] = items.splice(from, 1);
  items.splice(from + by, 0, item);
}

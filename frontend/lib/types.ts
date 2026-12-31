/** Los trámites del producto. Cada Ramo añade el suyo: `CIBER`. */
export type FixedKind = "ENDORSEMENT" | "CLAIM" | "PAYOUT" | "PREMIUM" | "RENEWAL";
export type Kind = FixedKind | (string & {});

export interface Line {
  kind: string;
  label: string;
  /** La Compañía lo ofrece hoy. Los retirados conservan su nombre en lo que ya tramitaron. */
  active: boolean;
}

export interface User {
  username: string;
  name: string;
  title: string;
  roles: string[];
  /** Pantallas de su menú, en orden. La primera es la de inicio. */
  screens: string[];
  /** Trámites que puede abrir. Las solicitudes de cualquier Ramo van con los Suplementos: ver `opensLines`. */
  kinds: Kind[];
  deleted_at: string | null;
}

export interface Approval {
  sub: string;
  name: string;
  action: string;
  justification: string;
  at: string;
}

/** Siniestros, Pagos, Primas o el tipo de un Ramo. */
export type Area = string;

export interface Review {
  required: number;
  approvals: Approval[];
  blocker: string | null;
  /** Desde la versión 5 de workflow. `ask`: no está; `look`: puede estar sin entender. */
  queue?: string;
  gaps?: { ask: string[]; look: string[] };
  /** Desde la versión 7: lo que tiene que cubrir el límite de quien decide. `area` nula: póliza sin localizar. */
  area?: Area | null;
  amount?: number;
  /** Solo en suscripción. Nulo: nadie puede llevarlo ahora. */
  assignee?: { sub: string; name: string } | null;
  /** La oferta que el bróker todavía puede aceptar tal como salió. */
  offer?: number;
  /** Desde la versión 15: con qué franquicias saldría la oferta al aprobar. */
  proposal?: {
    deductible: number;
    options: Quote[];
    valid_days: number;
    /** Desde la versión 17, con los recibos que saldrían. */
    effective_from?: string;
    effective_to?: string | null;
    billing?: Billing;
    /** Desde la versión 18: el bróker puede haber cambiado alguna. */
    coverages?: string[];
  };
}

export interface Quote {
  deductible: number;
  premium: number;
  /** Con recargos e impuestos, durante todo el contrato. */
  total?: number | null;
}

export interface Receipt {
  number: number;
  due: string;
  net: number;
  surcharge: number;
  taxes: number;
  total: number;
  paid_at: string | null;
}

/** Los recibos de un contrato y lo que suman. */
export interface Billing {
  frequency: "anual" | "semestral" | "trimestral" | "mensual";
  net: number;
  fractioning: number;
  taxes: [string, number][];
  total: number;
  receipts: Receipt[];
}

export interface Offer extends Quote {
  number: number;
  options: Quote[];
  coverages: string[];
  lines: [string, string][];
  effective_from: string;
  effective_to?: string | null;
  billing?: Billing | null;
  /** Lo que el bróker puede cambiar sin que lo vea nadie. */
  changeable?: { dates: [string, string] | null; payments: string[]; remove: string[]; add: string[] } | null;
  text: string;
  sent_at: string;
  valid_until: string;
  status: string;
  answer: {
    intent: string;
    quote: string;
    points: { kind: "CHANGE" | "CONDITION" | "QUESTION"; quote: string }[];
    changes?: { kind: "DATE" | "PAYMENT" | "ADD" | "REMOVE"; value: string; quote: string }[];
  } | null;
}

export interface CaseDocument {
  filename: string;
  sha256: string;
  pages: number;
  type?: DocType | null;
  /** Ausente en los expedientes anteriores a la Clasificación con IA. */
  sorting?: Sorting | null;
}

/** Quién dijo qué es un documento: el código, la IA o las palabras de reserva. */
export interface Sorting {
  by: "CODE" | "AI" | "RESERVE" | "NOBODY";
  why: string;
  /** Por qué no se ha dado por bueno. */
  doubt: string | null;
  proposed: DocType | null;
  proposed_kind: Kind | null;
  confidence: number | null;
  step: { version: string; model: string } | null;
}

export type DocType = "APPLICATION" | "MEDICAL" | "REPORT" | "INVOICE" | "NO_DATA" | "OTHER";

/** Un documento que se ha unido a la solicitud. */
export interface Enclosure {
  document: CaseDocument;
  at: string;
  /** Llegó en el mismo envío; si no, es una respuesta del bróker. */
  attachment?: boolean;
  fields?: string[];
  problem?: string | null;
}

export interface Fraud {
  score: number;
  level: "GREEN" | "AMBER" | "RED";
  alerts: string[];
}

export interface Payout {
  claim_id: string;
  beneficiary: string;
  iban: string;
  claim_approved_by: string;
  idempotency_key: string;
}

export interface Reconciliation {
  declared: number | null;
  expected: number | null;
  received: number | null;
  difference: number | null;
  bank_status: string;
}

export interface CaseRow {
  id: string;
  kind: Kind;
  namespace: string;
  channel: string;
  broker_id: string;
  broker_reference: string | null;
  customer_ref: string | null;
  title: string;
  status: string;
  queue: string | null;
  assigned_to: string | null;
  route: string | null;
  policy_id: string | null;
  amount: number | null;
  premium: number | null;
  config_version: string | null;
  workflow_version: number | null;
  /** Versión de las reglas de la compañía con las que se decide. */
  rules_version: string | null;
  qa_sampled: boolean;
  document: CaseDocument | null;
  waiting_until: string | null;
  sla_due_at: string | null;
  sla_breached: boolean;
  created_at: string;
  closed_at: string | null;
  archived_at: string | null;
  seeded: boolean;
  reasons: string[];
  review: Review | null;
  fraud: Fraud | null;
  payout: Payout | null;
  reconciliation: Reconciliation | null;
  pas_status: string | null;
}

export interface Evidence {
  value: string | number | boolean | null;
  confidence: number;
  page: number | null;
  quote: string | null;
  verified: boolean;
  note: string | null;
  gap?: "ABSENT" | "BLANK" | "UNCLEAR" | null;
  /** 0, la solicitud; n, el documento n de los que se le han unido. */
  source?: number;
}

export interface FieldSpec {
  name: string;
  label: string;
  type: string;
  critical: boolean;
  question?: string;
  options?: string[];
}

export interface Reading {
  format: "STANDARD" | "CHANGED" | "OTHER" | "SCANNED" | "EMAIL";
  name: string | null;
  differences: string[];
  ocr_pages: number[];
  unread_pages: number[];
}

/** Versión de IA que hizo un paso de la lectura: primero la Ingesta y después la Interpretación. */
export interface StepUse {
  agent_id: string;
  version: string;
  model: string;
  prompt_version: string;
}

/** Lo que consultó el agente cuando la tarifa no reconoce la actividad. */
export interface Research {
  version: string;
  end: string;
  reasons: string[];
  steps: {
    tool: string;
    argument: string;
    why: string;
    refused: string | null;
    result: {
      found: boolean;
      codes?: { code: string; label: string }[];
      label?: string;
      tariff_class?: string | null;
      hazards?: string[];
      date?: string;
      favourable?: boolean;
      notes?: string;
    } | null;
  }[];
}

/** Lo que proponen las reglas al vencer una póliza. Con `LAPSE`, la prima es la que saldría si se renueva. */
export interface RenewalProposal {
  outcome: "RENEW" | "CHANGE" | "LAPSE";
  premium_before: number;
  premium: number | null;
  loading: number;
  deductible_before: number;
  deductible: number;
  claims: { count: number; amount: number; ratio: number; open: number; siu: number };
  notice_limit: string;
}

export interface RenewalRow {
  policy_id: string;
  lob: string;
  holder_name: string;
  effective_to: string;
  days_left: number;
  notice_limit: string;
  case: CaseRow | null;
  proposal: RenewalProposal | null;
}

export interface CaseData {
  renewal?: RenewalProposal;
  shredded?: boolean;
  extraction?: {
    fields: Record<string, Evidence>;
    conflicts?: Record<string, Evidence>;
    reading?: Reading | null;
    summary: string;
    provider: string;
    model: string;
    steps?: StepUse[];
    redacted: Record<string, number>;
    injection_flags: string[];
  };
  enrichment?: Record<string, Record<string, unknown>> & {
    research?: Research;
    activity?: { code: string; label: string; tariff_class: string };
  };
  product?: { lob: string; version: string } | null;
  /** Nulo si falta un dato de la tarifa. */
  rating?: { premium: number; risk_profile: string; breakdown: { label: string; factor: number }[] } | null;
  decision?: { route: string; reasons: string[] };
  /** Reglas que han decidido sin nadie y quién responde de cada una. */
  automatic?: {
    rules: { rules: string; version: string; responsible: { sub: string; name: string } | null }[];
    workflow_version: number;
  };
  review?: Review;
  diff?: { field: string; before: unknown; after: unknown }[];
  premium_before?: number;
  premium_delta?: number | null;
  fraud?: Fraud;
  coverage?: { coverage: string | null; covered: boolean | null; deductible: number; claimed: number; payable: number };
  policy?: { id: string; status: string; signed_at?: string | null; effective_from?: string; effective_to?: string };
  shadow?: { version: string; route: string; agrees: boolean };
  payout?: Payout;
  transfer?: { id: string; status: string; at: string; replayed: boolean };
  reconciliation?: Reconciliation;
  request?: { fields: string[]; text: string; automatic: boolean; at: string; due_at: string };
  replies?: Enclosure[];
  offers?: Offer[];
}

export type Mode = "AUTOMATIC" | "MANUAL" | "EXTERNAL";

export interface Step {
  at: string | null;
  event: string;
  mode: Mode;
  actor: string | null;
  after: string | null;
  detail: string;
  case_id: string | null;
  kind: Kind | null;
  reference: string | null;
}

export interface History {
  steps: Step[];
  counts: Record<Mode, number>;
  hidden_cases: number;
}

export interface Policy {
  /** La externa: la ven el cliente y el bróker. */
  id: string;
  /** La del PAS, solo para el personal. */
  internal_ref: string;
  lob: string;
  broker_id: string;
  holder_name: string;
  status: string;
  premium: number;
  deductible: number;
  effective_from: string;
  effective_to: string;
  signed_at: string | null;
  insured_name: string | null;
  beneficiaries: string | null;
  /** Enmascarada: entera no sale del PAS. */
  iban: string | null;
  billing: Billing | null;
}

export interface PolicyHistory extends History {
  policy: Policy;
  cases: CaseRow[];
}

/** Lo que contesta la IA a una pregunta sobre un expediente. */
export interface Answer {
  question: string;
  outcome: "ANSWERED" | "NOT_FOUND" | "DECISION" | "UNSUPPORTED";
  message: string;
  statements: {
    text: string;
    quotes: {
      source: string;
      title: string;
      quote: string;
      place: { source: number; page: number; quote: string | null } | null;
    }[];
  }[];
  /** Frases que no se enseñan porque su cita no las respalda. */
  dropped: number;
  unread: string[];
  step: { version: string; model: string };
  simulated: boolean;
}

export interface CaseDetail extends Omit<CaseRow, "review" | "waiting_until" | "fraud" | "payout" | "reconciliation" | "reasons"> {
  data: CaseData;
  field_specs: FieldSpec[];
  llm_calls: { provider: string; model: string; tokens_in: number; tokens_out: number; prompt_version: string }[];
  notifications: { subject: string; body: string; channel: string; at: string }[];
}

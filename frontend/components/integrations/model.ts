import type { Tone } from "@/lib/format";

/** La forma de lo que contesta `backend/aip/services/gateway/interop.py`. */
export type BlockKey = "POLICIES" | "RECEIPTS" | "CLAIMS";

export const BLOCK: Record<BlockKey, string> = { POLICIES: "Pólizas", RECEIPTS: "Recibos", CLAIMS: "Siniestros" };

export interface Batch {
  id: string;
  broker: string;
  block: BlockKey;
  date: string;
  sequence: number;
  movements: number;
  status: string;
  errors: number;
  run_by: string;
  created_at: string;
}
export interface Batches {
  configured: boolean;
  pending: Partial<Record<BlockKey, number>>;
  rejected: Partial<Record<BlockKey, number>>;
  batches: Batch[];
}
export interface BatchDetail extends Omit<Batch, "errors"> {
  /** Nivel 1, la estructura del XML; nivel 2, la calidad de un movimiento. */
  errors: { level: 1 | 2; message: string; subject?: string }[];
  path: string;
  sha256: string;
  xml: string;
  events: { type: string; subject: string; policy_id: string | null; at: string }[];
}
export interface Records {
  id: string;
  records: { entity: string; data: unknown }[];
}
export interface Sent {
  id: number;
  event: string;
  subject: string;
  status: string;
  attempts: number;
  detail: string | null;
  reference: string | null;
  at: string;
  next_at: string | null;
}
export interface Connector {
  id: string;
  nombre: string;
  descripcion: string;
  direccion: "entrada" | "salida" | "ambas";
  url: string;
  eventos: string[];
  brokers: string[];
  counts: Record<string, number>;
  state: "UNUSED" | "OK" | "FAILING";
  recent: Sent[];
}
export interface Connectors {
  company: string;
  company_name: string;
  eiac: { entidad: string; mediadores: Record<string, string>; ramos: Record<string, string> } | null;
  connectors: Connector[];
}

export const ACK: Record<string, [string, Tone]> = {
  ACCEPTED: ["Aceptado", "ok"],
  REJECTED: ["Rechazado", "bad"],
  PENDING: ["En cola", "warn"],
};

export const EVENT: Record<string, string> = {
  "submission.received": "Solicitud recibida",
  "quote.offered": "Oferta enviada",
  "policy.bound": "Póliza emitida",
  "endorsement.issued": "Suplemento emitido",
  "policy.renewed": "Póliza renovada",
  "receipt.issued": "Recibo emitido",
  "receipt.paid": "Recibo cobrado",
  "receipt.mismatched": "Recibo con descuadre",
  "claim.opened": "Siniestro abierto",
  "claim.paid": "Siniestro pagado",
};

export const DIRECTION = {
  entrada: "Entrada: del bróker a la plataforma",
  salida: "Salida: de la plataforma a su sistema",
  ambas: "Entrada y salida",
};

export const ENTITIES = ["Submission", "Quote", "Policy", "Endorsement", "Renewal", "Receipt", "Claim", "ClaimPayment", "CloudEvent"];

/** La pantalla filtrada por una póliza o un expediente. */
export const linkTo = (ref: string, tab: "cdr" | "eiac" = "cdr") => `/integrations?tab=${tab}&ref=${encodeURIComponent(ref)}`;

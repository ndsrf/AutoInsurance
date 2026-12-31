import type { Line } from "./types";

const money = new Intl.NumberFormat("es-ES", { style: "currency", currency: "EUR", useGrouping: "always" });
const whole = new Intl.NumberFormat("es-ES", { style: "currency", currency: "EUR", maximumFractionDigits: 0, useGrouping: "always" });

export const eur = (v: number | null | undefined) => (v == null ? "–" : money.format(v));
export const eur0 = (v: number | null | undefined) => (v == null ? "–" : whole.format(v));
export const pct = (v: number, digits = 0) =>
  new Intl.NumberFormat("es-ES", { style: "percent", maximumFractionDigits: digits }).format(v);
/** «+4 %» o «−10 %». */
export const signed = (v: number) =>
  new Intl.NumberFormat("es-ES", { style: "percent", maximumFractionDigits: 0, signDisplay: "exceptZero" }).format(v);
export const num = (v: number) => new Intl.NumberFormat("es-ES", { useGrouping: "always" }).format(v);

/** Lee «1.250,50», «1250,50», «1.250» o «1250.5». NaN si no es un importe. */
export const parseEur = (text: string) => {
  const t = text.trim();
  return Number(t.includes(",") || /^\d{1,3}(\.\d{3})+$/.test(t) ? t.replaceAll(".", "").replace(",", ".") : t);
};

/** Un día sin hora: «2027-03-25». */
export const day = (iso: string) =>
  new Intl.DateTimeFormat("es-ES", { day: "2-digit", month: "short", year: "numeric", timeZone: "UTC" }).format(new Date(iso));

export const when = (iso: string | null) =>
  iso
    ? new Intl.DateTimeFormat("es-ES", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" }).format(
        new Date(iso),
      )
    : "–";

export function timeLeft(iso: string | null): string {
  if (!iso) return "";
  const min = Math.round((new Date(iso).getTime() - Date.now()) / 60000);
  if (min <= 0) return "SLA vencido";
  return min < 60 ? `${min} min` : `${Math.floor(min / 60)} h ${min % 60} min`;
}

export const KIND: Record<string, string> = {
  PROPERTY: "Property",
  LIFE: "Life",
  ENDORSEMENT: "Suplemento",
  CLAIM: "Siniestro",
  PAYOUT: "Pago",
  PREMIUM: "Prima",
  RENEWAL: "Renovación",
};

const FIXED = ["ENDORSEMENT", "CLAIM", "PAYOUT", "PREMIUM", "RENEWAL"];
export const isLine = (kind: string) => !FIXED.includes(kind);

/** Los Ramos se llaman como dice la Compañía: se añaden al entrar y cuando cambian. */
export function nameLines(lines: Line[]) {
  for (const l of lines) {
    KIND[l.kind] = l.label;
    if (l.active) RIGHT_TYPE[l.kind] = `Solicitud de ${l.label}`;
    else delete RIGHT_TYPE[l.kind];
  }
}

export const CHANNEL: Record<string, string> = {
  EMAIL: "Email",
  SFTP: "SFTP",
  API_DOC: "API (PDF)",
  API_JSON: "API (JSON)",
  INTERNAL: "Interno",
};

export type Tone = "ok" | "warn" | "bad" | "info" | "idle";

export const STATUS: Record<string, [string, Tone]> = {
  RECEIVED: ["Recibido", "idle"],
  PROCESSING: ["En proceso", "info"],
  PENDING_REVIEW: ["Pendiente de decisión", "warn"],
  WAITING_BROKER: ["Esperando al bróker", "info"],
  OFFER_SENT: ["Oferta enviada", "info"],
  OFFER_DECLINED: ["Oferta rechazada", "idle"],
  OFFER_EXPIRED: ["Oferta caducada", "idle"],
  PENDING_SIGNATURE: ["Pendiente de firma", "ok"],
  SIGNED: ["Firmada", "ok"],
  REJECTED: ["Rechazado", "bad"],
  SIU: ["Derivado a SIU", "bad"],
  PAYMENT_PENDING: ["Pago en curso", "info"],
  PAYMENT_BLOCKED: ["Pago bloqueado", "bad"],
  PAID: ["Pagado", "ok"],
  BLOCKED: ["Bloqueado", "bad"],
  IN_TRANSIT: ["Esperando fondos", "warn"],
  PREMIUM_PAID: ["Prima cobrada", "ok"],
  NOT_RENEWED: ["No se renueva", "bad"],
};

export const OFFER: Record<string, [string, Tone]> = {
  SENT: ["Enviada", "info"],
  REPLACED: ["Sustituida por otra", "idle"],
  ACCEPTED: ["Aceptada", "ok"],
  DECLINED: ["Rechazada", "bad"],
  EXPIRED: ["Caducada", "idle"],
  WITHDRAWN: ["Retirada", "warn"],
};

export const ROUTE: Record<string, string> = {
  AUTO_APPROVE: "Auto-aprobado",
  AUTO_REJECT: "Auto-rechazado",
  HUMAN_REVIEW: "Revisión humana",
  SIU: "SIU",
};

export const RENEWAL: Record<string, [string, Tone]> = {
  RENEW: ["Renovar igual", "ok"],
  CHANGE: ["Cambiar condiciones", "warn"],
  LAPSE: ["No renovar", "bad"],
};

export const DOCUMENT: Record<string, string> = {
  APPLICATION: "Solicitud",
  MEDICAL: "Documento médico",
  REPORT: "Informe",
  INVOICE: "Factura",
  NO_DATA: "Sin datos",
  OTHER: "Sin reconocer",
};

/** Lo que puede contestar la Clasificación. Los trámites llevan su nombre. */
export const RIGHT_TYPE: Record<string, string> = {
  PROPERTY: "Solicitud de Property",
  LIFE: "Solicitud de Life",
  ENDORSEMENT: "Suplemento",
  CLAIM: "Parte de siniestro",
  PREMIUM: "Justificante de prima",
  MEDICAL: DOCUMENT.MEDICAL,
  REPORT: DOCUMENT.REPORT,
  INVOICE: DOCUMENT.INVOICE,
  NO_DATA: DOCUMENT.NO_DATA,
  OTHER: DOCUMENT.OTHER,
};

export const FORMAT: Record<string, [string, Tone]> = {
  STANDARD: ["Conocido, sin IA", "ok"],
  CHANGED: ["Ha cambiado", "warn"],
  OTHER: ["No estándar", "warn"],
  SCANNED: ["Escaneado", "info"],
  EMAIL: ["Correo sin PDF", "info"],
};

/** Consultas que puede pedir la Investigación, y por qué terminó. */
export const LOOKUP: Record<string, string> = {
  "evaluation.company": "Registro mercantil",
  "evaluation.activities": "Catálogo de actividades",
  "evaluation.cnae": "Ficha CNAE",
  "evaluation.inspection": "Última inspección",
};
/** Lo que contestan las Consultas de un Ramo. */
export const ANSWER: Record<string, string> = {
  exposed_services: "Servicios expuestos en internet",
  mail_protected: "Correo protegido contra suplantación",
  leaks: "Filtraciones de credenciales conocidas",
  count: "Siniestros previos",
  flood: "Inundación",
  fire: "Incendio en la zona",
  covered: "Zona con cobertura",
  fire_station_km: "Parque de bomberos (km)",
  year: "Año según Catastro",
  qx_per_mille: "Mortalidad anual (por mil)",
};
export const LINE_LOOKUP: Record<string, string> = {
  dominio: "Dominio web",
  siniestralidad: "Siniestralidad previa",
  ubicacion: "Geolocalización",
  catastro: "Catastro",
  mortalidad: "Tablas actuariales",
};
export const RESEARCH_END: Record<string, string> = {
  DONE: "Terminada",
  MAX_LOOKUPS: "Agotó el máximo de Consultas",
  MAX_TOKENS: "Agotó su presupuesto de tokens",
  MAX_TIME: "Agotó su tiempo",
  PAUSED: "Agente en pausa",
  FAILED: "El agente o una Consulta no responden",
};

/** Los pasos de la lectura con IA que se anotan en el Expediente. */
export const STEP: Record<string, string> = {
  ingestion: "Ingesta",
  interpretation: "Interpretación",
  verification: "Comprobación",
};

export const EVENT: Record<string, string> = {
  CASE_RECEIVED: "Documento recibido del bróker",
  PAYOUT_ORDERED: "Orden de pago creada desde el siniestro",
  BROKER_NOTIFIED: "Aviso enviado al bróker",
  POLICY_IMPORTED: "Alta en la cartera inicial",
  SIGNED: "Firma externa recibida",
  SIGNATURE_REJECTED: "Firma externa rechazada",
  PREMIUM_PAID: "Prima cobrada",
  CONFIG_PINNED: "Versión de configuración fijada",
  DATA_EXTRACTED: "Datos extraídos",
  ACTIVITY_RESEARCHED: "Actividad investigada por el agente",
  RISK_ASSESSED: "Riesgo evaluado",
  ENDORSEMENT_ASSESSED: "Suplemento evaluado",
  CLAIM_ASSESSED: "Siniestro evaluado",
  ESCALATED_TO_HUMAN: "Escalado a una persona",
  SLA_BREACHED: "SLA vencido",
  HUMAN_APPROVE: "Firma registrada",
  HUMAN_REJECT: "Rechazo registrado",
  HUMAN_SEND_TO_SIU: "Derivación a SIU",
  INFO_REQUESTED: "Información solicitada al bróker",
  INFO_REQUESTED_AUTOMATICALLY: "Datos que faltan, pedidos al bróker",
  BROKER_REPLIED: "Respuesta del bróker",
  OFFER_SENT: "Oferta enviada al bróker",
  OFFER_ANSWERED: "El bróker contesta a la oferta",
  OFFER_ANSWER_RECORDED: "Respuesta a la oferta, registrada por una persona",
  OFFER_ACCEPTED: "Oferta aceptada",
  OFFER_DECLINED: "Oferta rechazada por el bróker",
  OFFER_EXPIRED: "Oferta caducada",
  OFFER_WITHDRAWN: "Oferta retirada",
  MAIL_MATCHED: "Correo sin referencia, unido por sus datos",
  MAIL_ASSIGNED: "Correo asignado por una persona",
  MAIL_UNASSIGNED: "Correo sin asignar recibido",
  MAIL_DISCARDED: "Correo sin asignar descartado",
  BROKER_DEADLINE_PASSED: "El bróker no ha contestado en plazo",
  FIELDS_CORRECTED: "Datos corregidos y recalculados",
  CASE_REFRESHED: "Datos actualizados",
  CASE_REASSIGNED: "Reasignado a otra persona",
  REVIEW_COMPLETED: "Revisión terminada",
  POLICY_SENT_TO_PAS: "Póliza volcada al PAS",
  ENDORSEMENT_SENT_TO_PAS: "Suplemento volcado al PAS",
  APPLICATION_REJECTED: "Solicitud rechazada",
  ENDORSEMENT_REJECTED: "Suplemento rechazado",
  RENEWAL_OPENED: "Vencimiento detectado",
  RENEWAL_ASSESSED: "Renovación evaluada",
  RENEWAL_SENT_TO_PAS: "Renovación volcada al PAS",
  RENEWAL_IN_FORCE: "Renovación en vigor",
  POLICY_NOT_RENEWED: "La póliza no se renueva",
  CLAIM_APPROVED: "Siniestro aprobado",
  CLAIM_REJECTED: "Siniestro rechazado",
  REFERRED_TO_SIU: "Derivado a SIU",
  PAYOUT_VALIDATED: "Controles de pago pasados",
  PAYOUT_BLOCKED: "Pago bloqueado",
  PAYOUT_REJECTED: "Pago rechazado",
  TRANSFER_SETTLED: "Transferencia liquidada",
  PAYOUT_COMPLETED: "Pago completado",
  PREMIUM_LOCATED: "Prima localizada en el PAS",
  FUNDS_IN_TRANSIT: "Esperando los fondos",
  BANK_CHECKED: "Banco consultado",
  PREMIUM_POSTED_TO_PAS: "Cobro registrado en el PAS",
  RECONCILIATION_REJECTED: "Conciliación rechazada",
  READING_REVIEWED: "Lectura revisada",
  CORRECTION_CAUSE: "Motivo de una corrección anotado",
  LEARNING_GROUPED: "Correcciones agrupadas por fallo",
  LEARNING_PROPOSED: "Cambio aprendido, propuesto como borrador",
  LEARNING_REFUSED: "Propuesta de la IA descartada por los controles",
  LEARNING_REVERTED: "Borrador para quitar un cambio aprendido",
  LEARNING_DISMISSED: "Fallo repetido descartado",
  QUESTION_ASKED: "Pregunta a la IA",
  QA_AGREE: "QA: conforme",
  QA_DISAGREE: "QA: discrepancia",
  GOLDEN_CASE_SAVED: "Guardado como caso del Golden Dataset",
  GOLDEN_CASE_WITHDRAWN: "Caso del Golden Dataset retirado",
  KILL_SWITCH: "Kill Switch",
  CONFIG_DRAFT: "Borrador creado",
  CONFIG_EVALUATED: "Borrador evaluado",
  CONFIG_ACTIVE: "Versión promocionada",
  CONFIG_SHADOW: "Versión en modo Shadow",
  CONFIG_TRIAL: "Modelo en pruebas",
  CONFIG_TRIAL_STOPPED: "Fin de la prueba de un modelo",
  PRODUCT_DRAFT: "Borrador de producto creado",
  PRODUCT_EVALUATED: "Borrador de producto evaluado",
  PRODUCT_ACTIVE: "Versión de producto promocionada",
  RULES_DRAFT: "Borrador de reglas guardado",
  RULES_EVALUATED: "Borrador de reglas evaluado",
  RULES_APPROVED: "Reglas aprobadas en parte",
  RULES_ACTIVE: "Reglas en vigor",
  RULES_SCHEDULED: "Reglas programadas",
  RULES_CANCELLED: "Programación de reglas cancelada",
  RULES_CHANGED: "Expediente pasado a otra versión de reglas",
  LIMIT_CHANGED: "Límite de autorización cambiado",
  AVAILABILITY_CHANGED: "Disponibilidad cambiada",
  USER_CREATED: "Usuario creado",
  USER_CHANGED: "Usuario modificado",
  USER_DELETED: "Usuario borrado",
  USER_RESTORED: "Usuario recuperado",
  CRYPTO_SHREDDING: "Borrado RGPD ejecutado",
};

export function show(value: unknown): string {
  if (value == null || value === "") return "–";
  if (typeof value === "boolean") return value ? "Sí" : "No";
  if (typeof value === "number") return num(value);
  if (Array.isArray(value)) return value.join(", ");
  return String(value);
}

export const temporalUrl = (namespace: string, id: string) =>
  `http://localhost:8233/namespaces/${namespace}/workflows/${encodeURIComponent(id)}`;

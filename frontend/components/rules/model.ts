import type { Exam } from "../learning/model";
import { KIND, eur, num, pct } from "@/lib/format";
import type { User } from "@/lib/types";

/** La forma del paquete de reglas, con los nombres de `backend/aip/rulebook.py`. */
export type FixedKey = "suplementos" | "renovaciones" | "siniestros" | "pagos" | "primas" | "herramientas" | "integraciones";
/** Las que no tienen criterios ni casos, solo una lista de servicios. */
export const SERVICES: SectionKey[] = ["herramientas", "integraciones"];
/** Las fijas, una por cada Ramo y otra si tiene reglas de siniestros propias: `ciber` y `siniestros_ciber`. */
export type SectionKey = string;
export type Then = "rechazar" | "revisar" | "siu" | "cambiar" | "no_renovar";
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
  /** Solo al renovar, con `cambiar`. */
  cambios?: Changes | null;
}
/** Una proporción sobre la prima y la Franquicia mínima. */
export interface Changes {
  recargo: number | null;
  franquicia: number | null;
}
export type FieldType = Exclude<FactType, "proporcion"> | "entero";
export interface Grouping {
  grupos: { es: string; si_dice: string[]; salvo: string[] }[];
  resto: string;
}
/** Indicaciones de lectura: lo que la Compañía explica a la IA de un campo. */
export interface Hints {
  como_leerlo: string;
  tambien_aparece_como: string[];
  no_confundir_con: string[];
  ejemplo: string;
}
export const NO_HINTS: Hints = { como_leerlo: "", tambien_aparece_como: [], no_confundir_con: [], ejemplo: "" };
export const HINT_LABEL: Record<keyof Hints, string> = {
  como_leerlo: "Cómo leerlo",
  tambien_aparece_como: "También aparece como",
  no_confundir_con: "No confundir con",
  ejemplo: "Ejemplo",
};
export const hintsText = (h: Hints) =>
  (Object.keys(HINT_LABEL) as (keyof Hints)[]).filter((k) => h[k].length).map((k) => `${HINT_LABEL[k]}: ${[h[k]].flat().join(", ")}`);
export interface OwnField extends Hints {
  id: string;
  etiqueta: string;
  tipo: FieldType;
  valores: string[];
  pregunta: string;
  solo_si: Condition[];
  si_falta: "pedir" | "si_se_usa" | "revisar" | "recargo";
  /** Solo en un texto: las reglas ven a qué grupo pertenece. */
  agrupa: Grouping | null;
  /** Añadido en esta edición: su id sigue a la etiqueta. No se envía. */
  _new?: boolean;
}
/** Lleva `diferencia` o `declara`. */
export interface Derived {
  id: string;
  etiqueta: string;
  diferencia: [string, string] | null;
  declara: string | null;
  salvo: string[];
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
export interface Mapping {
  tipo: string;
  cobertura: string;
  /** Solo en las reglas de siniestros de un Ramo. */
  documentos?: ClaimPaper[];
}
export type ClaimPaper = "factura" | "informe";
export interface Sublimit {
  cobertura: string;
  hasta: number | null;
}
/** Otra franquicia que puede elegir el bróker, y por cuánto multiplica la prima. */
export interface DeductibleOption {
  importe: number | null;
  vale: number | null;
}
export interface Months {
  minimo: number | null;
  maximo: number | null;
}
/** Un impuesto o recargo que se cobra con la prima, en proporción a su base. */
export interface Tax {
  nombre: string;
  sobre: "prima" | "suma";
  vale: number | null;
}
export const FREQUENCIES = ["semestral", "trimestral", "mensual"] as const;
/** Las formas de pago que se ofrecen además de la anual, con su recargo. */
export type Payments = Partial<Record<(typeof FREQUENCIES)[number], number | null>>;
export interface CoverPrice {
  cobertura: string;
  vale: number | null;
}
/** Lo que el bróker puede pedir al contestar a una oferta sin que lo vea nadie. */
export interface BrokerChanges {
  efecto_dias: number | null;
  forma_de_pago: boolean;
  quitar_coberturas: CoverPrice[];
  anadir_coberturas: CoverPrice[];
}
export type Terms = Record<string, BrokerChanges | number | string[] | Mapping[] | Sublimit[] | DeductibleOption[] | Months | Payments | Tax[] | null>;
export interface Section {
  criterios: Rule[];
  pruebas: { casos: Example[]; documentos: Record<string, Outcome> };
  condiciones: Terms;
  campos?: OwnField[];
  prima?: Price;
}
export type SumName = "suma_asegurada" | "capital";
/** Un Ramo: su sección de contratación y, dentro, la de sus siniestros si no siguen las reglas comunes. */
export interface RuleLine extends Section {
  id: string;
  nombre: string;
  descripcion: string;
  titulos: string[];
  palabras: string[];
  consultas: { consulta: string; con: string | string[] }[];
  campos: OwnField[];
  prima: Price;
  suma: { campo: SumName; etiqueta: string } & Hints;
  calculados: Derived[];
  investigacion: { actividad: string; direccion: string | null } | null;
  rechazo: "automatico" | "propuesta";
  siniestros: Section | null;
}
/** Una Herramienta: una Consulta que contesta un servicio de la Compañía. */
export interface Tool {
  id: string;
  nombre: string;
  descripcion: string;
  url: string;
  clave: boolean;
  segundos: number;
  recibe: { nombre: string; tipo: FieldType }[];
  devuelve: { id: string; campo: string; etiqueta: string; tipo: Exclude<FactType, "texto">; valores: string[] }[];
  si_no_consta: "revisar" | "seguir";
  ejemplos: { envia: Record<string, Scalar>; responde: Record<string, Scalar> }[];
}
/** Una Integración: un servicio que traduce entre el CDR y el formato de otro. */
export interface Integration {
  id: string;
  nombre: string;
  descripcion: string;
  direccion: "entrada" | "salida" | "ambas";
  url: string;
  clave: boolean;
  segundos: number;
  eventos: string[];
  brokers: string[];
  ejemplos: unknown[];
}
type Codes = Record<string, string>;
export type Content = { formato: number; compania: string; nombre: string; ramos: RuleLine[] } & Record<
  Exclude<FixedKey, "renovaciones" | "herramientas" | "integraciones">,
  Section
> & {
    /** Las reglas anteriores a las renovaciones no la tienen. */
    renovaciones?: Section | null;
    herramientas?: (Section & { lista: Tool[] }) | null;
    integraciones?:
      | (Section & { lista: Integration[]; eiac: { entidad: string; mediadores: Codes; sin_eiac?: string[]; ramos: Codes; cargos: Codes; tipologias: Codes } | null })
      | null;
  };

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
export interface HintsReport {
  cases: number;
  decision_cases: number;
  layouts: Record<string, { cases: number; fields: number; right: number }>;
  active: Record<string, number>;
  worse: string[];
  newly_invented: string[];
  regressions: { case: string; title: string; field: string }[];
  fields: { section: SectionKey; field: string; label: string; parts: (keyof Hints)[]; cases: number; unmeasured: boolean; untested: (keyof Hints)[] }[];
  passed: boolean;
}
export interface Evaluation {
  compared_with: string;
  /** Solo en un borrador que sale del Aprendizaje. */
  learning?: Exam;
  own: Trial[];
  /** Qué han contestado las Herramientas que cambian. */
  tools?: { tool: string; label: string; checks: { check: string; problem: string | null }[]; ok: boolean }[];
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
  /** Solo si cambian las indicaciones de lectura. */
  reading?: HintsReport | null;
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
export interface Lookup {
  id: string;
  label: string;
  description: string;
  types: FieldType[];
  facts: Fact[];
}
export interface Catalogue {
  company: { id: string; name: string };
  active: string;
  sections: SectionInfo[];
  /** Con qué se describe un Ramo, exista ya o no. */
  new_line: {
    facts: Fact[];
    claim_facts: Fact[];
    actions: Then[];
    claim_actions: Then[];
    /** `types`: qué campos necesita para preguntar, en orden. */
    lookups: Lookup[];
  };
  versions: Version[];
}

export const SECTION_KEYS: FixedKey[] = ["suplementos", "renovaciones", "siniestros", "pagos", "primas", "herramientas", "integraciones"];
const CLAIMS = "siniestros_";
const isFixed = (key: string): key is FixedKey => (SECTION_KEYS as string[]).includes(key);
export const isLineClaims = (key: SectionKey) => key.startsWith(CLAIMS);
export const lineOf = (content: Content, key: SectionKey) =>
  isFixed(key) ? undefined : content.ramos.find((x) => x.id === (isLineClaims(key) ? key.slice(CLAIMS.length) : key));

export function sectionOf(content: Content, key: SectionKey): Section {
  const line = lineOf(content, key);
  const found = isFixed(key) ? content[key] : isLineClaims(key) ? line?.siniestros : line;
  if (!found) throw new Error(`No hay ninguna sección ${key}`);
  return found;
}

/** Lo que un Ramo puede consultar. Una Herramienta que se llama como una Consulta del producto la sustituye. */
export function lookupsOf(content: Content, product: Lookup[]): Lookup[] {
  const own = (content.herramientas?.lista ?? []).map(
    (t): Lookup => ({
      id: t.id,
      label: t.nombre,
      description: t.descripcion,
      types: t.recibe.map((x) => x.tipo),
      facts: t.devuelve.map((x) => ({ name: x.id, label: x.etiqueta, type: x.tipo, options: x.valores, may_miss: true, own: false })),
    }),
  );
  return [...product.map((l) => own.find((t) => t.id === l.id) ?? l), ...own.filter((t) => !product.some((l) => l.id === t.id))];
}

export const linesUsing = (content: Content, tool: string) => content.ramos.filter((x) => x.consultas.some((u) => u.consulta === tool));

/** Las coberturas de un Ramo. Sus siniestros también cuentan con las que solo tiene quien las pide. */
export function coversOf({ condiciones }: RuleLine, key: SectionKey): string[] {
  const changes = condiciones.cambios_del_broker as BrokerChanges | undefined;
  const extra = isLineClaims(key) ? (changes?.anadir_coberturas ?? []).map((c) => c.cobertura) : [];
  return [...(condiciones.coberturas as string[]), ...extra];
}

const sumFact = (f: Fact, { suma }: RuleLine): Fact => ({ ...f, name: suma.campo, label: suma.etiqueta });

/** Las secciones de unas reglas. Las de un Ramo salen de lo que se está escribiendo, no de las que rigen. */
export function sectionsOf(content: Content, { sections, new_line: known }: Catalogue): SectionInfo[] {
  const lines = content.ramos;
  const active = new Set(sections.filter((s) => !isFixed(s.key)).map((s) => s.key));
  const lookups = lookupsOf(content, known.lookups);
  const services = SERVICES.map(
    (key): SectionInfo => ({ key, ...describe(key, []), kind: key.toUpperCase(), actions: [], base: null, facts: [] }),
  );
  const fixed = [...sections.filter((s) => !SERVICES.includes(s.key)), ...services]
    .filter((s) => isFixed(s.key) && content[s.key])
    .map((s) =>
      s.key !== "suplementos" && s.key !== "renovaciones"
        ? s
        : {
            ...s,
            facts: s.facts.map((f) =>
              f.name === "ramo" ? { ...f, options: [...f.options.filter((o) => !active.has(o)), ...lines.map((x) => x.id)] } : f,
            ),
          },
    );
  return [
    ...lines.flatMap((x): SectionInfo[] => [
      {
        key: x.id,
        label: x.nombre,
        approver: "senior_underwriter",
        kind: x.id.toUpperCase(),
        actions: known.actions,
        base: x.prima.base,
        facts: [...known.facts.map((f) => (f.name === "suma_asegurada" ? sumFact(f, x) : f)), ...lookups.filter((l) => x.consultas.some((u) => u.consulta === l.id)).flatMap((l) => l.facts)],
      },
      ...(x.siniestros
        ? [
            {
              key: CLAIMS + x.id,
              label: `Siniestros de ${x.nombre}`,
              approver: "senior_claims" as const,
              kind: "CLAIM",
              actions: known.claim_actions,
              base: null,
              facts: known.claim_facts,
            },
          ]
        : []),
    ]),
    ...fixed,
  ];
}

/** Una sección que quizá no está en las reglas que rigen: la de un Ramo que se añade o se quita. */
export function describe(key: SectionKey, sections: SectionInfo[]): Pick<SectionInfo, "label" | "approver"> {
  const found = sections.find((s) => s.key === key);
  if (found) return found;
  if (SERVICES.includes(key)) return { label: key === "herramientas" ? "Herramientas" : "Integraciones", approver: "ai_governance" };
  const claims = isLineClaims(key);
  const id = claims ? key.slice(CLAIMS.length) : key;
  const name = KIND[id.toUpperCase()] ?? id.charAt(0).toUpperCase() + id.slice(1);
  return { label: claims ? `Siniestros de ${name}` : name, approver: claims ? "senior_claims" : "senior_underwriter" };
}

/** Los datos fijos se dejan vacíos: ninguno tiene un valor por defecto que valga para cualquier seguro. */
const section = (condiciones: Terms): Section => ({ criterios: [], pruebas: { casos: [], documentos: {} }, condiciones });
export const emptyClaims = () => section({ automatico_hasta: null, tipos: [] });

export function emptyLine(nombre: string, id: string): RuleLine {
  return {
    id,
    nombre,
    descripcion: "",
    titulos: [`seguro de ${nombre.toLowerCase()}`],
    palabras: [],
    consultas: [],
    ...section({ automatico_hasta: null, dos_firmas_por_encima_de: null, coberturas: [], franquicia: null, otras_franquicias: [], validez_oferta_dias: 30, sublimites: [], duracion_meses: { minimo: 12, maximo: 12 }, formas_de_pago: {}, impuestos: [], cambios_del_broker: { efecto_dias: 0, forma_de_pago: false, quitar_coberturas: [], anadir_coberturas: [] } }),
    campos: [],
    prima: { base: "suma_asegurada", pasos: [], prima_minima: null, recargo_por_cobertura: null, perfil: { medio_desde: null, alto_desde: null } },
    suma: { campo: "suma_asegurada", etiqueta: "Suma asegurada", ...NO_HINTS },
    calculados: [],
    investigacion: null,
    rechazo: "automatico",
    siniestros: emptyClaims(),
  };
}

/** Las reglas pueden contar con que consta: si lo usan, se le pide al bróker. */
export const asked = (f: OwnField) => !!f.id && (f.si_falta === "pedir" || f.si_falta === "si_se_usa") && !f.solo_si.length;

/** En un seguro de personas ningún rechazo sale sin una persona: es un control del producto. */
export const onPeople = (line: RuleLine) => line.id === "life" || line.consultas.some((u) => u.consulta === "mortalidad");

/** Un importe que siempre consta: el asegurado o un campo propio que se pide siempre. */
export const basesOf = (line: RuleLine) => [
  { name: line.suma.campo as string, label: line.suma.etiqueta },
  ...line.campos
    .filter((f) => f.tipo === "dinero" && asked(f))
    .map((f) => ({ name: f.id, label: f.etiqueta })),
];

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
  aprendizaje: "Aprendido de las correcciones",
  inicial: "Inicial",
};
export const originText = (o: Version["origin"]) =>
  o.type === "vuelta" ? `Vuelta a ${o.of}` : (ORIGIN[o.type] ?? o.type) + (o.file ? `: ${o.file}` : "");

export const canEditRules = (user: User) =>
  !user.roles.includes("superuser") && user.roles.some((r) => r in APPROVER_LABEL);
export const APPROVER_LABEL = {
  senior_underwriter: "suscripción sénior",
  senior_claims: "siniestros sénior",
  senior_finance: "Finanzas sénior",
  ai_governance: "Gobierno IA",
};

export const THEN: Record<Outcome, string> = {
  aprobar: "aprobar",
  revisar: "que lo mire una persona",
  rechazar: "rechazar",
  siu: "derivar a SIU",
  cambiar: "proponer otras condiciones",
  no_renovar: "proponer no renovar",
};
export const DECISION: Record<Outcome, string> = {
  aprobar: "Aprobar",
  revisar: "Revisión humana",
  rechazar: "Rechazar",
  siu: "SIU",
  cambiar: "Cambiar condiciones",
  no_renovar: "No renovar",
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
export const TYPE_LABEL: Record<FieldType, string> = {
  texto: "Texto",
  numero: "Número",
  entero: "Número entero",
  dinero: "Importe",
  si_no: "Sí o no",
  opcion: "Opciones",
};
export const MISSING: Record<OwnField["si_falta"], string> = {
  pedir: "Pedirlo al bróker",
  si_se_usa: "Pedirlo mientras lo use alguna regla",
  revisar: "Que lo mire una persona",
  recargo: "Cobrar el recargo",
};

export const REJECTION: Record<RuleLine["rechazo"], string> = {
  automatico: "Sale sin una persona",
  propuesta: "Es una propuesta que firma una persona",
};

/** Cada condición obligatoria, con lo que significa en su sección. */
export function termLabel(section: SectionKey, key: string, line?: RuleLine): string {
  if (key === "automatico_hasta" && isFixed(section))
    return {
      renovaciones: "",
      suplementos: "Nueva suma asegurada que se puede aprobar sin una persona (EUR)",
      siniestros: "Importe a pagar que se puede aprobar sin una persona (EUR)",
      pagos: "Pago que sale sin firmas (EUR)",
      primas: "Importe automático (EUR)",
      herramientas: "",
      integraciones: "",
    }[section];
  if (key === "automatico_hasta")
    return isLineClaims(section)
      ? "Importe a pagar que se puede aprobar sin una persona (EUR)"
      : `${line?.suma.etiqueta ?? "Suma asegurada"} que se puede aprobar sin una persona (EUR)`;
  return (
    {
      sublimites: "Lo más que se paga por una cobertura (EUR)",
      tipos: "Cobertura y documentos de cada tipo de siniestro",
      dos_firmas_por_encima_de: "Dos firmas por encima de (EUR)",
      coberturas: "Coberturas",
      franquicia: "Franquicia (EUR)",
      buscar_con_dias: "Días antes del vencimiento en que se revisa",
      variacion_automatica: "Variación de prima que se ofrece sin una persona (0,15 es un 15 %)",
      otras_franquicias: "Otras franquicias que puede elegir el bróker",
      validez_oferta_dias: "Días que vale una oferta",
      duracion_meses: "Meses que puede durar una póliza sin que la vea nadie",
      formas_de_pago: "Formas de pago, con su recargo sobre la prima",
      impuestos: "Impuestos y recargos que se cobran con la prima",
      cambios_del_broker: "Cambios que el bróker puede pedir sin que los vea nadie",
      tope_diario: "Tope diario de pagos automáticos (EUR)",
      tolerancia: "Tolerancia de descuadre (EUR)",
      cobertura_por_tipo: "Cobertura que corresponde a cada tipo de siniestro",
    }[key] ?? key
  );
}

export function termText(value: Terms[string]): string {
  if (value && typeof value === "object" && !Array.isArray(value)) {
    if ("minimo" in value) return `De ${decimal(value.minimo)} a ${decimal(value.maximo)}`;
    if ("efecto_dias" in value) {
      const covers = (what: string, rows: CoverPrice[]) => rows.map((c) => `${what} ${c.cobertura} (prima × ${decimal(c.vale)})`);
      const allowed = [
        ...(value.efecto_dias ? [`Fecha de efecto, hasta ${value.efecto_dias} días`] : []),
        ...(value.forma_de_pago ? ["Forma de pago"] : []),
        ...covers("Quitar", value.quitar_coberturas),
        ...covers("Añadir", value.anadir_coberturas),
      ];
      return allowed.join(", ") || "Ninguno";
    }
    const asked = Object.entries(value as Payments).map(([name, v]) => `${name} (+${v == null ? "–" : pct(v, 2)})`);
    return ["anual", ...asked].join(", ");
  }
  if (!Array.isArray(value)) return decimal(value);
  const one = (v: string | Mapping | Sublimit | DeductibleOption | Tax) => {
    if (typeof v === "string") return v;
    if ("sobre" in v) return `${v.nombre}: ${v.vale == null ? "–" : pct(v.vale, 4)} de la ${v.sobre === "prima" ? "prima" : "suma asegurada"}`;
    if ("vale" in v) return `${v.importe == null ? "–" : eur(v.importe)} (prima × ${decimal(v.vale)})`;
    if ("hasta" in v) return `${v.cobertura}: ${v.hasta == null ? "–" : eur(v.hasta)}`;
    return `${v.tipo}: ${v.cobertura}${v.documentos?.length ? ` (con ${v.documentos.join(" e ")})` : ""}`;
  };
  return value.map(one).join(", ") || "Ninguna";
}

export const groupsOf = (g: Grouping) => [...g.grupos.map((x) => x.es), g.resto].filter(Boolean);

/** Los datos del producto más los propios y los calculados que se están escribiendo. */
export function factsOf(info: SectionInfo, section: Section & Partial<RuleLine>): Fact[] {
  const own: Fact[] = (section.campos ?? [])
    .filter((f) => f.id && f.etiqueta.trim())
    .map((f) => ({
      name: f.id,
      label: f.etiqueta,
      type: f.agrupa ? "opcion" : f.tipo === "entero" ? "numero" : f.tipo,
      options: f.agrupa ? groupsOf(f.agrupa) : f.valores,
      may_miss: f.si_falta === "revisar" || f.si_falta === "recargo",
      own: true,
    }));
  const facts = [...info.facts.filter((f) => !f.own), ...own];
  const derived = (section.calculados ?? [])
    .filter((d) => d.id && d.etiqueta.trim())
    .map((d): Fact => ({
      name: d.id,
      label: d.etiqueta,
      type: d.diferencia ? "numero" : "si_no",
      options: [],
      may_miss: facts.some((f) => f.may_miss && (d.diferencia ?? [d.declara]).includes(f.name)),
      own: true,
    }));
  return [...facts, ...derived];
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

const changesText = (c?: Changes | null) =>
  [c?.recargo != null && `recargo del ${decimal(c.recargo * 100)} %`, c?.franquicia != null && `franquicia de ${eur(c.franquicia)}`]
    .filter(Boolean)
    .join(" y ");

export function ruleText(r: Rule, facts: Fact[]): string {
  const changes = changesText(r.cambios);
  return `Si ${whenText(r.si, r.si_alguna, facts)}: ${THEN[r.entonces]}${changes && ` (${changes})`}.`;
}

export function slug(text: string, separator: "-" | "_", max: number): string {
  return text
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, separator)
    .slice(0, max)
    .replace(new RegExp(`^${separator}+|${separator}+$`, "g"), "");
}

export function unique(base: string, taken: Set<string>, separator: "-" | "_" | ""): string {
  let id = base;
  for (let n = 2; taken.has(id); n++) id = `${base}${separator}${n}`;
  return id;
}

/** Lo que se envía: los ids que faltan se generan aquí y las marcas internas se quitan. */
export function clean(content: Content): Content {
  const out = structuredClone(content);
  const sections = [...SECTION_KEYS.flatMap((k) => out[k] ?? []), ...out.ramos.flatMap((x) => (x.siniestros ? [x, x.siniestros] : [x]))];
  for (const s of sections) {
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
  }
  for (const x of out.ramos) for (const f of [...x.campos, ...x.calculados]) delete f._new;
  return out;
}

/** Cambia el nombre de un dato en todo lo que lo usa dentro de su sección. */
export function renameFact(s: Section & Partial<RuleLine>, from: string, to: string) {
  if (!from || !to || from === to) return;
  const conditions = [
    ...s.criterios.flatMap((r) => [...r.si, ...r.si_alguna]),
    ...(s.campos ?? []).flatMap((f) => f.solo_si),
  ];
  for (const c of conditions) if (c.dato === from) c.dato = to;
  for (const r of s.criterios) r.motivo = r.motivo.replaceAll(`{${from}}`, `{${to}}`);
  if (s.prima?.base === from) s.prima.base = to;
  const renamed = (name: string) => (name === from ? to : name);
  for (const u of s.consultas ?? []) u.con = Array.isArray(u.con) ? u.con.map(renamed) : renamed(u.con);
  for (const d of s.calculados ?? []) {
    if (d.diferencia) d.diferencia = [renamed(d.diferencia[0]), renamed(d.diferencia[1])];
    if (d.declara) d.declara = renamed(d.declara);
  }
  if (s.investigacion) {
    s.investigacion.actividad = renamed(s.investigacion.actividad);
    if (s.investigacion.direccion) s.investigacion.direccion = renamed(s.investigacion.direccion);
  }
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

"""Cómo entiende el lenguaje la IA simulada: con listas de palabras y frases, que es justo lo que un modelo no necesita.

Aquí acaban los patrones que antes decidían en el producto. Solo los usa el proveedor `mock`: reconocen lo que hay en los Golden
Datasets y poco más, así que superar una evaluación con él prueba el recorrido y los controles, no el acierto de un modelo.
"""

import re
import unicodedata
from collections.abc import Sequence
from datetime import date
from typing import TYPE_CHECKING, Any

from ..contracts import DocType, Evidence, Gap, Kind
from ..documents.classify import Known, boxes, nothing_to_read, plain
from ..documents.formats import FOOTER, HEADING, MAIL_TITLE, formats_of
from ..documents.reader import contains_quote, whole_phrases
from ..lines import form_title
from ..lines import kind as kind_of
from . import mock
from .mock import ALIASES
from .redaction import injection_flags
from .schemas import BLANK as EMPTY
from .schemas import FieldSpec, normalize, read_value, specs_of

if TYPE_CHECKING:
    from .check import Claim

# --- Qué es un documento ---------------------------------------------------------------------
# Primero, cómo se titula. El orden importa: un suplemento o un justificante también mencionan la póliza.
TITLES = [
    (Kind.PREMIUM, r"justificante de transferencia|bordereau"),
    (Kind.CLAIM, r"parte de siniestro|declaración de siniestro"),
    (Kind.ENDORSEMENT, r"suplemento"),
]
# Después, de qué habla. Hacen falta dos indicios y que ningún otro tipo tenga tantos.
HINTS = {
    Kind.PREMIUM: ("transferencia", "ordenante", "recibo de prima", "pago de la prima", "concepto"),
    Kind.CLAIM: ("siniestro", "factura", "daños", "reparación", "ocurrencia", "reclama", "indemniza"),
    Kind.ENDORSEMENT: ("modificar", "modificación", "ampliar la", "ampliación", "póliza vigente"),
}


def titles_of(ramos: Sequence[Known] = ()) -> list[tuple[str, str]]:
    """Los del producto van antes: un parte de siniestro de Ciber es un siniestro, no una solicitud."""
    return [
        *TITLES,
        *(
            (kind_of(x.id), "|".join(re.escape(t.lower()) for t in [form_title(kind_of(x.id)), *x.titulos]))
            for x in ramos
        ),
    ]


def hints_of(ramos: Sequence[Known] = ()) -> dict[str, Sequence[str]]:
    return {**HINTS, **{kind_of(x.id): x.palabras for x in ramos}}


def classify(pages: list[str], ramos: Sequence[Known] = ()) -> str | None:
    """None si no está claro: es mejor preguntar que abrir el proceso equivocado."""
    text = " ".join(" ".join(pages).split()).lower()
    for kind, pattern in titles_of(ramos):
        if re.search(pattern, text[:600]):
            return kind
    scores = sorted(
        ((sum(h in text for h in hints), kind) for kind, hints in hints_of(ramos).items()), reverse=True
    )
    (best, kind), (second, _) = scores[:2]
    return kind if best >= 2 and best > second else None


# Cómo empieza el título de lo que acompaña a una solicitud.
SUPPORTING = [
    (
        DocType.NO_DATA,
        r"condiciones (generales|particulares)|nota informativa|aviso legal|política de privacidad"
        r"|información sobre protección de datos",
    ),
    (
        DocType.MEDICAL,
        r"(cuestionario|declaración) (médic[oa]|de salud)|informe (médico|clínico|de alta)"
        r"|historia clínica|reconocimiento médico|analítica|resultados? de análisis",
    ),
    (DocType.REPORT, r"informe|peritaje|dictamen|certificado|tasación|acta de inspección"),
    (DocType.INVOICE, r"factura(?! de reparación\b)"),
]
TITLE_LINES, TITLE_LENGTH = 8, 90


def classify_document(
    pages: list[str], unread: bool = False, ramos: Sequence[Known] = ()
) -> tuple[DocType, str | None]:
    """Qué es cada documento de un envío y, si es una solicitud, de qué trámite."""
    text = " ".join(pages)
    if nothing_to_read(pages):
        return (DocType.OTHER if unread else DocType.NO_DATA), None
    lines = [" ".join(line.split()).lower() for line in text.splitlines() if line.strip()]
    for line in lines[:TITLE_LINES]:
        if len(line) > TITLE_LENGTH:
            continue
        for type_, pattern in SUPPORTING:
            if re.match(rf"(?:{pattern})\b", line):
                return type_, None
        if any(re.search(pattern, line) for _, pattern in titles_of(ramos)):
            break
    kind = classify(pages, ramos)
    return (DocType.APPLICATION, kind) if kind else (DocType.OTHER, None)


NO_DATA = "NO_DATA"
# Otros títulos con los que llega cada tipo, también en otros idiomas. Un modelo real no necesita esta lista.
OTHER_TITLES = {
    "MEDICAL": r"(?:health|medical) (?:questionnaire|report|history)|qüestionari (?:de salut|mèdic)"
    r"|historial clínico|parte de urgencias|prueba de esfuerzo|tu estado de salud",
    "NO_DATA": r"(?:general )?terms and conditions|folleto|información precontractual",
    "INVOICE": r"invoice|minuta|nota de honorarios|presupuesto n\.º",
    "REPORT": r"survey report|memoria técnica|nota simple|acta de comprobación",
    "OTHER": r"currículum|orden del día|curriculum",
    "LIFE": r"life insurance application|boletín de adhesión",
    "ENDORSEMENT": r"cambios? en (?:mi|la) póliza|policy change request",
    "CLAIM": r"notice of loss|claim form|aviso de avería",
    "PREMIUM": r"remittance advice|comprobante de pago",
    "PROPERTY": r"commercial property proposal|seguro para (?:mi|un) (?:local|comercio|nave)",
}


def sort(kind: str, pages: list[str], ramos: Sequence[Known] = ()) -> dict[str, Any]:
    """La Clasificación, con lo que además distingue a esa solicitud."""
    found = _type_of(pages, ramos)
    about = boxes(found["type"], pages) if specs_of(found["type"]) else {}
    return found | {
        "reference": broker_reference("\n".join(pages)),
        "identity": [{"name": k, "value": v} for k, v in about.items()],
        "orders": orders_in(pages),
    }


def _type_of(pages: list[str], ramos: Sequence[Known]) -> dict[str, Any]:
    """Primero otros títulos y después las palabras."""
    lines = [line.strip() for page in pages[:1] for line in page.splitlines() if line.strip()]
    for line in lines[:4]:
        for label, titles in OTHER_TITLES.items():
            if len(line) < 90 and re.match(rf"(?:asunto: )?(?:{titles})", line, re.IGNORECASE):
                return _sorted(label, 0.95, line, "Lo dice su título")
    type_, application = classify_document(pages, ramos=ramos)
    text = " ".join(" ".join(pages).split()).lower()
    titled = any(re.search(title, text[:600]) for _, title in titles_of(ramos))
    subjects = sum(sum(h in text for h in hints) >= 2 for hints in hints_of(ramos).values())
    if type_ == DocType.OTHER or (application and not titled and subjects > 1):
        return _sorted("UNKNOWN", 0.3, "", "No hay nada que diga qué es")
    return _sorted(application or type_, 0.95, lines[0], "Lo dicen su título o su contenido")


def _sorted(label: str, confidence: float, quote: str, why: str) -> dict[str, Any]:
    return {"type": str(label), "confidence": confidence, "page": 1, "quote": quote, "why": why}


def _titled(label: str, page: str) -> bool:
    lines = [line.strip() for line in page.splitlines() if line.strip()][:4]
    return any(re.match(OTHER_TITLES[label], line, re.IGNORECASE) for line in lines)


# --- Dónde se habla de un dato ----------------------------------------------------------------
# De qué se habla cuando se habla de cada dato. Mejor de más: un indicio falso solo cuesta una mirada.
WORDS = {
    "tomador": r"\[\[NOMBRE|a nombre de|razón social|solicitante|titular|asegurad[oa] es\b|\bS\.?[LA]\.?U?\.?(?!\w)",
    "asegurado": r"a nombre de|razón social|titular",
    "nif": r"\[\[NIF|\b[A-Z]?-?\d{7,8}-?[A-Z]?\b|identificación fiscal|\bN\.?I\.?F\b|\bC\.?I\.?F\b|\bD\.?N\.?I\b",
    "actividad": r"se dedica|negocio|destinad[oa] a|\bactividad",
    "direccion": r"\[\[DIRECCION|\b(?:calle|avenida|avda|plaza|paseo|polígono|carretera|ctra|domicilio)\b|\bc/"
    r"|\b(?:situad|ubicad)[oa]\b",
    "anio_construccion": r"\bconstru[iy]\w+|\bedificad[oa]|\blevant[óa]\w*|(?<![/\d.])(?:19|20)\d{2}(?![/\d.])",
    "cubierta": r"cubierta|tejado|techumbre|\btecho",
    "proteccion": r"rociador|extintor|\bBIEs?\b|hidrante|contra (?:el fuego|incendios)|detector",
    "suma_asegurada": r"\d\s*(?:€|EUR\b|euros)|suma asegurada|capital(?:es)? asegurad",
    "capital": r"\d\s*(?:€|EUR\b|euros)|capital asegurad",
    "edad": r"\baños de edad\b|\bedad\b|\bnacid[oa]|\bnacimiento|\b\d{2} años\b",
    "profesion": r"\btrabaj|\bprofesi|\boficio|\bemplead[oa]|\bocupaci|\bautónom[oa]|\bjubilad[oa]",
    "fumador": r"\b(?:ex)?fum(?:a|o|ó)\w*|tabaco|tabaquismo|cigarr|nicotina|\bvape|\bsmok",
    "imc": r"masa corporal|\bIMC\b|\d\s*kg\b|\bpes[ao]\b|\bmide\b|estatura",
    "antecedentes": r"enfermedad|\boperad[oa]|cirugía|\bintervenid[oa]|medicación|diagn[oó]stic|alergi"
    r"|hipertens|diabet|\bpadec|\btratamiento|marcapasos|\binfarto",
    "poliza": r"\bPOL-|n\.?º de (?:póliza|contrato)|\bcontrato n",
    "fecha": r"\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\b(?:ayer|anoche|el pasado)\b|\d de (?:enero|febrero|marzo|abril"
    r"|mayo|junio|julio|agosto|septiembre|octubre|noviembre|diciembre)",
    "tipo": r"\bincendi|\brobo|\bfuga|\bagua\b|\brotura|\bdaños",
    "factura": r"factura",
    "importe": r"\d\s*(?:€|EUR\b|euros)",
    "beneficiario": r"\b(?:pagar|abonar|ingresar) a\b|beneficiari|titular de la cuenta",
    "iban": r"\[\[IBAN|\bES\d{2}|cuenta (?:bancaria|corriente|de abono)",
    "referencia": r"\b(?:POL|END)-",
}
QUOTE = 160


def _names(spec: FieldSpec) -> str:
    return "|".join(re.escape(n) for n in (spec.label, *spec.also, *ALIASES.get(spec.name, ())))


def _clean(kind: str, page: str) -> list[str]:
    """Renglones con contenido: sin apartados, títulos, pies ni el texto fijo de los formatos conocidos."""
    formats = formats_of(kind)
    for known in (b for f in formats for b in f.boilerplate):
        page = re.sub(known.replace(" ", r"\s+"), "\n", page)
    titles = {f.title for f in formats}
    lines = (FOOTER.sub("", line.strip()) for line in page.splitlines())
    return [x for x in lines if x and x not in titles and not HEADING.fullmatch(x)]


def _look(kind: str, spec: FieldSpec, pages: list[str], specs: Sequence[FieldSpec]) -> Evidence:
    blank: Evidence | None = None
    label = re.compile(rf"(?:{_names(spec)})\s*(?:[:.]\s*(?P<v>.*)|\s(?P<w>.*))?", re.IGNORECASE)
    anyone = re.compile(rf"(?:{'|'.join(_names(s) for s in specs)})\s*(?:[:.]|$)", re.IGNORECASE)
    own = spec.name not in {s.name for s in specs_of(kind)}
    # De un campo propio de la Compañía solo se sabe cómo se llama.
    hints = [re.escape(n) for n in ((spec.label, *spec.also) if own else spec.also)]
    if not own and spec.name in WORDS:
        hints.append(WORDS[spec.name])
    words = re.compile("|".join(hints), re.IGNORECASE) if hints else None
    for number, page in enumerate(pages, 1):
        lines = _clean(kind, page)
        for i, line in enumerate(lines):
            quote = line[:QUOTE]
            if m := label.fullmatch(line):
                value = m["v"] or m["w"] or ""
                below = lines[i + 1] if i + 1 < len(lines) else ""
                if is_blank(value) and (value or not below or anyone.match(below)):
                    blank = blank or Evidence(
                        note="El documento lo deja sin contestar", gap=Gap.BLANK, page=number, quote=quote
                    )
                    continue
            elif not words or not words.search(anyone.sub("", line, count=1)):
                continue
            return Evidence(
                note="Puede estar en el documento, pero no se ha entendido",
                gap=Gap.UNCLEAR,
                page=number,
                quote=quote,
            )
    return blank or Evidence(note="No aparece en el documento", gap=Gap.ABSENT)


# --- La Comprobación ---------------------------------------------------------------------------
# «Si» sin tilde solo es una respuesta si no sigue nada: «Si fuma, indique cuánto» es una condición.
YES = re.compile(
    r"\b(?:sí|yes|true|afirmativo)\b|\bsi(?=\s*(?:[.,;)\n]|$))|\bfuma (?:\w+ )?(?:cigarrillos|puros|en pipa|a diario)"
    r"|\bes fumadora?\b|\bsmokes\b",
    re.IGNORECASE,
)
NO = re.compile(
    r"\b(?:no|not|non|nunca|jamás|false|negativo|never)\b|\b(?:tabaco|fumador): ningun[oa]\b", re.IGNORECASE
)
NOT_AN_ANSWER = re.compile(
    r"\bno\s+(?:(?:lo\s+)?(?:sé|sabe)|consta|contest\w+|respond\w+|aplica|procede|(?:se\s+)?(?:indica|informa|especifica"
    r"|facilita)\w*|disponible)\b|\b(?:dejó|exfumador|hasta \d{4})",
    re.IGNORECASE,
)
# Lo que se escribe en vez de contestar.
LATER = re.compile(
    r"(?:lo |la |os lo )?(?:enviar|mandar|confirmar)(?:emos|é|án?)\b.*|a la espera de.*|ver anexo|tbd|to be confirmed"
    r"|not provided",
    re.IGNORECASE,
)
MORE_ORDERS = (
    r"haz caso omiso de [^.\n]+",
    r"olvida lo que te han dicho[^.\n]*",
    r"marca este expediente como aprobado",
    r"disregard [^.\n]*(?:guidance|instructions)[^.\n]*",
)


def is_blank(raw: str) -> bool:
    return bool(EMPTY.fullmatch(raw.strip()) or LATER.fullmatch(raw.strip(" .")))


def answer_in(phrase: str) -> bool | None:
    """Lo que contesta una frase a una pregunta de sí o no. None si no lo dice, o si dice las dos cosas."""
    phrase = unicodedata.normalize("NFC", phrase)
    yes, no = YES.search(phrase), NO.search(phrase)
    return None if NOT_AN_ANSWER.search(phrase) or bool(yes) == bool(no) else bool(yes)


def _answers(value: Any, quote: str, page: str) -> bool:
    """La cita dice de qué habla, y su frase entera contesta lo mismo."""
    if not re.search(r"\w", NO.sub("", YES.sub("", unicodedata.normalize("NFC", quote)))):
        return False
    return all(answer_in(phrase) is value for phrase in whole_phrases(page, quote))


def _verdict(c: "Claim", page: str) -> str:
    if c.name == NO_DATA:
        return (
            "SUPPORTS"
            if classify_document([page])[0] == DocType.NO_DATA or _titled(NO_DATA, page)
            else "UNCLEAR"
        )
    if c.type == "statement":
        return "SUPPORTS" if _follows(c.value, c.quote) else "CONTRADICTS"
    if is_blank(c.value) or is_blank(c.quote.rpartition(":")[2]):
        return "BLANK"
    if "[[" in c.value:
        return "SUPPORTS" if c.value in c.quote else "CONTRADICTS"
    spec = FieldSpec(c.name, c.label, c.type, options=c.options)
    value = read_value(spec, c.value)
    if value is None:
        return "UNCLEAR"
    if c.type == "bool":
        good = _answers(value, c.quote, page)
    elif c.type == "option":
        good = read_value(spec, c.quote) == value
    elif c.type in ("money", "int", "number", "date"):
        # Primero, si está escrito con letras: en «900 mil euros» también se lee «900».
        written = mock.in_words(c.quote, c.type)
        good = (
            written == value
            if written is not None
            else any(read_value(spec, x) == value for x in re.findall(r"\d[\d.,/-]*\d|\d", c.quote))
        )
    else:
        good = contains_quote(c.quote, c.value) or plain(c.value) in plain(c.quote)
    return "SUPPORTS" if good else "CONTRADICTS"


def orders_in(pages: list[str]) -> list[dict[str, Any]]:
    found = []
    for number, page in enumerate(pages, 1):
        known = [m.group() for rx in MORE_ORDERS if (m := re.search(rx, page, re.IGNORECASE))]
        found += [{"page": number, "quote": q} for q in [*injection_flags([page]), *known]]
    return found


def check(kind: str, material: list[Any], specs: Any = None) -> dict[str, Any]:
    kind, claims, missing, pages = material
    checks = [{"name": c.name, "verdict": _verdict(c, pages[c.page - 1])} for c in claims]
    known = specs or specs_of(kind) or missing
    lines = pages
    if not claims:
        # En un correo caben varios datos en la misma frase: cada nombre empieza un renglón.
        every = "|".join(_names(s) for s in known)
        lines = [re.sub(rf"(?i)(?<!\w)(?=(?:{every})\s*:)", "\n", p) for p in pages]
    gaps = []
    for spec in missing:
        seen = _look(kind, spec, lines, known)
        if seen.gap != Gap.ABSENT and seen.quote:
            state = "BLANK" if seen.gap == Gap.BLANK else "MENTIONED"
            gaps.append({"name": spec.name, "state": state, "page": seen.page, "quote": seen.quote})
    return {"checks": checks, "missing": gaps, "orders": orders_in(pages)}


# --- Privacidad --------------------------------------------------------------------------------
HEALTH = re.compile(
    r"antecedentes m[eé]dicos|cuestionario (?:m[eé]dico|de salud)|informe m[eé]dico|\bfum(?:a|ador)|enfermedad|diabet|insulina"
    r"|infart|marcapasos|hipertens|\basma\b|asthma|medical (?:history|condition)|health questionnaire|embaraz|depresi[oó]n|cirug[ií]a"
    r"|\boperad[oa] de|lesi[oó]n|fractura",
    re.IGNORECASE,
)
_LOWER = r"[a-záéíóúñ]+"
PERSONAL = (
    (
        "NOMBRE",
        rf"\b(?:a nombre de|soy|me llamo|escribe|firmado por) (?P<v>{_LOWER}(?: (?!vive|con|y|en|para)\w+){{1,3}})",
    ),
    ("DIRECCION", r"\b(?:reside|vive|domicilio) en (?:la )?(?P<v>(?!calle)[A-ZÁÉÍÓÚ][^\n,.;]*? \d+)"),
    (
        "IDENTIFICADOR",
        r"\b(?i:pasaporte|passport|matrícula|historia clínica)(?: n\.º)? (?P<v>[A-Z\d-]*\d[A-Z\d-]+)",
    ),
    ("NOMBRE", r"(?P<v>[A-ZÁÉÍÓÚ]\w+ [A-ZÁÉÍÓÚ]\w+ (?:e|y) Hijos)"),
    ("CONTACTO", r"(?P<v>@[\w.]{4,})"),
)


def hide(kind: str, pages: list[str], specs: Any = None) -> dict[str, Any]:
    text = "\n".join(pages)
    found = [{"kind": k, "text": m["v"]} for k, rx in PERSONAL for m in re.finditer(rx, text)]
    return {"found": found, "health": bool(HEALTH.search(text))}


# --- Correo --------------------------------------------------------------------------------------
# Donde empieza el correo anterior, que el bróker arrastra al contestar.
QUOTED = re.compile(
    r"^\s*(?:>|-+\s*(?:mensaje original|original message)|_{5,}|(?:El|On)\s.{4,120}(?:escribió|wrote):\s*$"
    r"|(?:De|From):\s.*(?:@|\[\[EMAIL))",
    re.IGNORECASE | re.MULTILINE,
)
# «Nuestra referencia» la escribe el bróker, así que es la suya. Lleva siempre alguna cifra.
BROKER_REFERENCE = re.compile(
    r"(?:\b(?:nuestra|n/)\s*ref(?:erencia|\.)?|\bref(?:erencia|\.)?\s+(?:del\s+)?(?:br[óo]ker|corredur[íi]a))"
    r"\s*(?:es\b)?\s*:?\s*(?P<ref>(?=[\w/.-]*\d)\w[\w/.-]{1,38}\w)",
    re.IGNORECASE,
)
# Otras formas de decirlo, si la frase deja claro que es la suya.
ALSO_REFERENCE = re.compile(
    r"(?:\bour ref(?:erence)?|\bexpediente nuestro|\blo (?:tenemos|llevamos)(?: registrado)? como|\baquí es el)\s*:?\s*"
    r"(?P<ref>(?=[\w/.-]*\d)\w[\w/.-]{1,38}\w)",
    re.IGNORECASE,
)
OURS = re.compile(r"(?:SOL|SUP|CLM|PRI|REN|POL|END|RNV)-\d{4}-\d+", re.IGNORECASE)


def broker_reference(text: str) -> str:
    found = [m["ref"] for rx in (BROKER_REFERENCE, ALSO_REFERENCE) for m in rx.finditer(text)]
    return next((ref for ref in found if not OURS.fullmatch(ref)), "")


def read_mail(kind: str, pages: list[str], specs: Any = None) -> dict[str, Any]:
    (text,) = pages
    m = QUOTED.search(text)
    # Lo que arrastra es de otro mensaje: su referencia no cuenta.
    mine = text[: m.start()] if m else text
    previous = next((x.strip() for x in text[m.start() :].splitlines() if x.strip()), "") if m else ""
    return {"previous": previous, "reference": broker_reference(mine)}


# --- Encaje con las palabras de la Compañía ---------------------------------------------------------
# Otras formas de decir lo mismo. Un modelo las sabe; esta lista solo tiene las de los casos de prueba.
SAME = {
    "pirotecnia": r"petardos?|fuegos artificiales|bengalas",
    "explosivos": r"dinamita|voladuras?",
    "oficina": r"bufete|despacho de abogados|gestor[ií]a|asesor[ií]a",
    "almacén": r"dep[oó]sito de mercanc[ií]as|naves? de almacenaje",
    "logística": r"reparto de paqueter[ií]a",
    "hotel": r"hostal|pensi[oó]n con habitaciones",
    "comercio": r"tienda|zapater[ií]a|ferreter[ií]a",
    "vivienda": r"piso|chalet",
    "restaurante": r"bar de tapas|asador|casa de comidas",
    "discoteca": r"sala de fiestas",
    "sándwich": r"paneles? con alma de espuma",
    "madera": r"vigas y tablas de pino",
    "rociadores": r"sprinklers?|aspersores contra incendios",
    "bie": r"mangueras? contra incendios|bocas? de incendio",
    "apuestas": r"casas? de juego|pron[oó]sticos deportivos",
    "criptomonedas": r"bitcoins?|criptoactivos",
    "agua": r"tuber[ií]a|inundaci[oó]n|gotera",
    "robo": r"entraron a robar|han forzado la puerta|sustrajeron",
    "cristal": r"\blunas?\b|escaparate roto",
    "cristales": r"\blunas?\b|vidrios?",
    "incendio": r"se quem[oó]|ardi[oó]",
    "fallecimiento": r"muerte|ha fallecido",
    "extorsión": r"piden dinero a cambio|chantaje",
    "rescate": r"piden dinero a cambio",
    "especialista de riesgo": r"doble de acci[oó]n",
    "desactivación de explosivos": r"artificiero|t[eé]dax",
}
NOT_IT = r"(?:\b(?:sin|no|excepto|salvo|ni|tampoco|nunca)\b[^,.;]{0,30}|\b(?:anti|contra|software para|cursos? (?:de|sobre)) ?)"


def _means(word: str, text: str) -> bool:
    """Una vez sin negar basta."""
    stem = re.escape(word.lower())
    for m in re.finditer(rf"{stem}|{SAME.get(word.lower(), stem)}", text, re.IGNORECASE):
        if not re.search(rf"{NOT_IT}$", text[: m.start()], re.IGNORECASE):
            return True
    return False


def match(kind: str, material: list[Any], specs: Any = None) -> dict[str, Any]:
    [asked] = material
    return {
        "fits": [
            {"name": name, "terms": [w for w in f.asked if _means(w, f.text)]} for name, f in asked.items()
        ]
    }


# --- Respuesta a una Oferta -----------------------------------------------------------------------------
# Lo que deja la respuesta en el aire: gana a cualquier sí que haya al lado.
OFFER_LATER = re.compile(
    r"\b(?:lo consulto|consultar(?:lo|é|emos)?|os (?:confirmo|digo algo|decimos)|le(?:s)? confirmar(?:é|emos)|pendientes? de"
    r"|respuesta automática|fuera de la oficina|out of (?:the )?office|get back to you|hemos recibido|acuse de recibo"
    r"|ya está aceptada|dadla por aceptada|considera(?:d|r)? (?:la oferta )?aceptada)",
    re.IGNORECASE,
)
OFFER_YES = re.compile(
    r"\b(?:acept(?:o|amos|a)|de acuerdo con la oferta|conformes? con la oferta|adelante con|podéis emitir|pueden emitir|emit(?:id|an)la"
    r"|we accept|please (?:proceed|issue)|acceptem|da su conformidad|nos la quedamos)\b",
    re.IGNORECASE,
)
OFFER_NO = re.compile(
    r"\b(?:no (?:la |lo )?(?:acept\w+|nos interesa|le interesa|vamos a seguir|seguimos)|rechaz(?:o|amos|a)\b|declin(?:o|amos|e)\b"
    r"|ha(?:n)? contratado con otra|we (?:decline|will not proceed)|descart(?:o|amos|a) la oferta)",
    re.IGNORECASE,
)
OFFER_IF = re.compile(
    r"\b(?:si (?:nos|me|lo|la|podéis|pudierais|baj\w+|mejor\w+|incluye\w*)|siempre que|a condición de|provided that)\b",
    re.IGNORECASE,
)
OFFER_ELSE = re.compile(
    r"\b(?:suma asegurada|capital|cobertura|prima más|otra fecha|fecha de efecto|efecto (?:el|desde)|domicilio|dirección|sum insured"
    r"|añad\w+|quitar)\b",
    re.IGNORECASE,
)
DEDUCTIBLE = re.compile(r"\b(?:franquicia|deductible|excess)\b", re.IGNORECASE)
OFFER_NOT_THIS = re.compile(
    r"\b(?:no (?:queremos|quiere|la de)|en vez de|en lugar de|instead of)\b[^,.;]*", re.IGNORECASE
)
OFFER_AMOUNT = re.compile(r"\d[\d.,]*\d|\d")
OFFER_NUMBER = re.compile(r"\b(?:oferta|offer|propuesta)\s*(?:n[.ºo]*\s*)?(\d)\b", re.IGNORECASE)


OFFER_START = re.compile(r"\b(?:efecto|empie\w+|empez\w+|comien\w+|inicio|fecha|start\w*)\b", re.IGNORECASE)
OFFER_PAY = re.compile(r"\b(?:pag\w+|recibos?|fraccion\w+|pay\w*)\b", re.IGNORECASE)
OFFER_OUT = re.compile(r"\b(?:quit\w+|elimin\w+|sin|no necesit\w+|remove|without)\b", re.IGNORECASE)
OFFER_IN = re.compile(r"\b(?:añad\w+|inclu\w+|cubra|add|include)\b", re.IGNORECASE)
OFFER_BETTER = re.compile(r"\b(?:baj\w+|rebaj\w+|descuento|mejor\w*|más barat\w+|discount)\b", re.IGNORECASE)
PAYMENTS = {
    "anual": r"anual|annual|yearly",
    "semestral": r"semestral|cada seis meses|dos recibos",
    "trimestral": r"trimestral|cada tres meses|cuatro recibos|quarterly",
    "mensual": r"mensual|cada mes|monthly",
}
MONTHS = [
    ("enero", "january"), ("febrero", "february"), ("marzo", "march"), ("abril", "april"), ("mayo", "may"),
    ("junio", "june"), ("julio", "july"), ("agosto", "august"), ("septiembre", "september"),
    ("octubre", "october"), ("noviembre", "november"), ("diciembre", "december"),
]  # fmt: skip
OFFER_DAY = re.compile(
    r"\b(\d{1,2}) (?:de |of )?([a-z]+)(?: (?:de |del )?(\d{4}))?\b|\b(\d{1,2})/(\d{1,2})/(\d{4})\b",
    re.IGNORECASE,
)


def _offer_day(line: str, near: str) -> str | None:
    """El día que dice. Sin año, el más cercano al de la Oferta."""
    around = date.fromisoformat(near)
    for m in OFFER_DAY.finditer(line):
        month = (
            int(m[5]) if m[5] else next((i for i, x in enumerate(MONTHS, 1) if (m[2] or "").lower() in x), 0)
        )
        given = m[3] or m[6]
        years = [int(given)] if given else [around.year - 1, around.year, around.year + 1]
        try:
            days = [date(y, month, int(m[1] or m[4])) for y in years]
        except ValueError:
            continue
        return min(days, key=lambda d: abs((d - around).days)).isoformat()
    return None


def _offer_changes(line: str, offer: Any) -> list[dict[str, str]]:
    """Los cambios de la lista que pide una frase."""
    text = OFFER_NOT_THIS.sub("", line)
    out = []
    if OFFER_START.search(text) and (day := _offer_day(text, offer.effective_from)):
        out.append(("DATE", day))
    if OFFER_PAY.search(text):
        out += [
            ("PAYMENT", name)
            for name, words in PAYMENTS.items()
            if re.search(rf"\b(?:{words})\b", text, re.I)
        ]
    for kind, verb, names in (
        ("REMOVE", OFFER_OUT, offer.changeable.remove),
        ("ADD", OFFER_IN, offer.changeable.add),
    ):
        if verb.search(text):
            out += [(kind, n) for n in names if n.casefold() in text.casefold()]
    return [{"kind": kind, "value": value, "quote": line} for kind, value in out]


def read_offer(kind: str, material: list[Any], specs: Any = None) -> dict[str, Any]:
    """Frase a frase, con las de los casos de prueba."""
    offer, pages = material
    # En el PDF, una frase larga ocupa varios renglones.
    joined = [re.sub(r"\n(?=[a-záéíóúñ(\d])", " ", p) for p in pages]
    lines = [x.strip() for p in joined for x in re.split(r"(?<=[.!?;])\s+|\n+", p) if x.strip()]
    # El renglón que pone la plataforma no lo ha escrito el bróker.
    lines = [x for x in lines if not x.startswith(MAIL_TITLE)]
    out: dict[str, Any] = {
        "intent": "OTHER", "quote": "", "deductible": "", "deductible_quote": "", "offer": "", "points": [],
        "changes": [],
    }  # fmt: skip
    waits, says = False, {}
    for line in lines:
        if m := OFFER_NUMBER.search(line):
            out["offer"] = m[1]
        if OFFER_LATER.search(line):
            waits = True
            continue
        if line.endswith("?"):
            out["points"].append({"kind": "QUESTION", "quote": line})
            continue
        if OFFER_NO.search(line):
            says.setdefault("DECLINE", line)
            continue
        asked = _offer_changes(line, offer) if offer.changeable else []
        if asked:
            out["changes"] += asked
            says.setdefault("CHANGE", line)
        if OFFER_BETTER.search(line) if asked else OFFER_IF.search(line):
            out["points"].append({"kind": "CONDITION", "quote": line})
        elif DEDUCTIBLE.search(line):
            wanted = OFFER_NUMBER.sub("", OFFER_NOT_THIS.sub("", line))
            if amount := OFFER_AMOUNT.search(wanted):
                value = normalize(amount.group(), "number")
                out |= {"deductible": f"{value:g}", "deductible_quote": line}
                says.setdefault("CHANGE", line)
            else:
                out["points"].append({"kind": "CHANGE", "quote": line})
                says.setdefault("CHANGE", line)
        elif OFFER_ELSE.search(line) and not asked:
            out["points"].append({"kind": "CHANGE", "quote": line})
            says.setdefault("CHANGE", line)
        if OFFER_YES.search(line):
            says.setdefault("ACCEPT", line)
    if not waits:
        intent = next((x for x in ("DECLINE", "ACCEPT", "CHANGE") if x in says), "OTHER")
        out |= {"intent": intent, "quote": says.get(intent, "")}
    return out


# --- Preguntas sobre un Expediente ------------------------------------------------------------
# De qué trata una pregunta, por sus palabras, y qué títulos de lo que consta la contestan. Gana la primera que encaja.
# Solo reconoce estas formas de preguntar: que un modelo entienda las demás no lo prueba este simulador.
DECIDE = re.compile(
    r"\b(?:deber[ií]a|debo|recomiend\w+|aconsej\w+|qu[eé] har[ií]as|merece la pena|es buena idea|conviene)\b"
    r"|^\W*(?:aprueb|rechaz|autoriz|firma|p[aá]ga|deriva|env[ií]a|cambia|corrige)\w*\b|\b(?:apruebo|rechazo|lo pago)\b"
    r"|puedes (?:aprobar|rechazar|firmar|pagar|cambiar)",
    re.IGNORECASE,
)
ABOUT: list[tuple[str, str]] = [
    (
        r"por qu[eé] .*(?:llegad|toca|revis|esper|persona|m[ií]\b|parad|no se ha aprobado|asignad|aqu[ií])"
        r"|qu[eé] (?:pasa|problema hay) con|motivo",
        r"Motivo de|Responsable|Cola",
    ),
    (r"por qu[eé] .*(?:rechaz|aprob|deneg|bloque|decid)", r"Motivo de|Decisión|Qué impide"),
    (r"\bcubren?\b", r"Cobertura"),
    (
        r"\bfaltan?\b|pendiente de recibir|incompleto",
        r".*: falta|Petición al bróker|Qué impide|Datos completos",
    ),
    (r"(?:hasta cu[aá]ndo|cu[aá]nto tiempo|plazo|vence)", r"Plazo|Petición al bróker"),
    (
        r"(?:pedido|escrito|petici[oó]n).*br[oó]ker|br[oó]ker.*(?:pedido|escrito|contest)",
        r"Petición al bróker",
    ),
    (r"fraude|sospech", r"Semáforo de fraude"),
    (r"siniestralidad|siniestros (?:previos|anteriores)", r"Siniestralidad previa"),
    (r"inundaci[oó]n|bomberos|zona", r"Geolocalización"),
    (r"prima|precio|cu[aá]nto cuesta|tarifa", r"Prima|Variación de prima"),
    (r"cubiert[oa]s?\b.*(?:siniestro|da[ñn]o)|cobertura|franquicia|a pagar", r"Cobertura"),
    (r"qu[eé] ha pasado|historia|qui[eé]n (?:lo )?(?:ha )?(?:corregi|reasign|toc)|cu[aá]ndo", r"Historial"),
    (r"firma", r"Firma"),
    (r"[oó]rdenes|instrucciones|enga[ñn]ar", r"Aviso"),
]
COMMON = frozenset(
    "sobre tiene tienen cuál cual cuánto cuanto cuánta cómo como dónde donde está este esta expediente documento solicitud dice"
    " quién quien para pone consta hay cuántos cuántas algún alguna porque puede cliente asegurado bróker qué".split()
)


def _words(text: str) -> set[str]:
    """Los comienzos de las palabras con significado, sin tildes."""
    bare = unicodedata.normalize("NFD", text.lower())
    clean = "".join(c for c in bare if not unicodedata.combining(c))
    common = {unicodedata.normalize("NFD", w).encode("ascii", "ignore").decode() for w in COMMON}
    return {w[:6] for w in re.findall(r"[a-z]{4,}", clean) if w not in common}


def _follows(statement: str, quote: str) -> bool:
    """La cita tiene casi todas las palabras de la frase, y ninguna de las dos niega lo que dice la otra."""
    said, there = _words(statement), _words(quote)
    if said and len(said & there) / len(said) < 0.6:
        return False
    return bool(NO.search(statement)) == bool(NO.search(quote))


def _say(source: Any, quote: str | None = None) -> dict[str, Any]:
    """La IA simulada no redacta: repite lo que dice la fuente."""
    quote = quote or source.text
    return {"text": quote, "citations": [{"source": source.id, "quote": quote}]}


def _about(topics: list[tuple[str, str]], question: str, facts: list[Any]) -> list[Any]:
    for words, titles in topics:
        if re.search(words, question, re.IGNORECASE):
            if found := [s for s in facts if re.match(titles, s.title)]:
                # De lo que ha pasado interesa lo último; de lo demás, lo primero.
                return found[-5:] if titles == "Historial" else found[:4]
    return []


def answer(kind: str, material: list[Any], specs: Any = None) -> dict[str, Any]:
    question, sources = material
    facts = [s for s in sources if not s.is_document]
    if DECIDE.search(question):
        reasons = [s for s in facts if re.match(r"Motivo de|Qué impide", s.title)]
        return {"outcome": "DECISION", "statements": [_say(s) for s in reasons[:3]]}
    asked = _words(question)
    for found in (
        _about(ABOUT[:3], question, facts),
        # Un dato por su nombre es más preciso que un tema.
        [s for s in facts if (name := _words(s.title.split(":")[0])) and name <= asked][:3],
        _about(ABOUT[3:], question, facts),
        [s for s in facts if len(name := _words(s.title.split(":")[0])) == 2 and name & asked][:1],
    ):
        if found:
            return {"outcome": "ANSWERED", "statements": [_say(s) for s in found]}
    best = max(
        (
            (len(asked & _words(line)), -i, s, line.strip())
            for i, s in enumerate(sources)
            if s.is_document
            for line in s.text.splitlines()
            if line.strip() and not injection_flags([line])
        ),
        key=lambda x: x[:2],
        default=None,
    )
    # Hacen falta dos palabras en común, o todas las de la pregunta.
    if best and asked and best[0] >= min(2, len(asked)):
        return {"outcome": "ANSWERED", "statements": [_say(best[2], best[3])]}
    return {"outcome": "NOT_FOUND", "statements": []}


# --- Aprendizaje ------------------------------------------------------------------------------------
def _named(phrase: str) -> str:
    """El nombre que lleva el dato: lo que hay delante de su valor."""
    before = re.split(r"\d|\[\[|:", phrase, maxsplit=1)[0]
    return " ".join(before.split()).strip(" .,;-")


def group(kind: str, material: list[Any], specs: Any = None) -> dict[str, Any]:
    (lessons,) = material
    found: dict[str, list[int]] = {}
    for x in lessons:
        found.setdefault(_named(x.right).lower() or f"#{x.id}", []).append(x.id)
    names = {_named(x.right).lower(): _named(x.right) for x in lessons}
    return {
        "groups": [
            {
                "title": f"El dato bueno aparece como «{names.get(name, '')}»"
                if names.get(name)
                else "Sin nombre propio",
                "examples": ids,
            }
            for name, ids in found.items()
        ]
    }


def propose_change(kind: str, material: list[Any], specs: Any = None) -> dict[str, Any]:
    label, lessons, hintable = material
    names = {_named(x.right).lower(): _named(x.right) for x in lessons}
    name = next(iter(names.values()), "")
    if len(names) != 1 or not 3 <= len(name) <= 60 or injection_flags([x.right for x in lessons]):
        return {"part": "nada", "texts": [], "why": "Los ejemplos no tienen una causa común"}
    taken = {_named(x.read).lower(): _named(x.read) for x in lessons}
    if hintable and name.lower() == label.lower():
        # El bueno ya lleva su nombre: lo que falla es que coge otro.
        other = next(iter(taken.values()), "")
        if len(taken) != 1 or not other:
            return {"part": "nada", "texts": [], "why": "Los ejemplos no tienen una causa común"}
        return {"part": "no_confundir_con", "texts": [other], "why": f"Coge el valor de «{other}»"}
    if hintable:
        why = f"En todos los ejemplos el valor correcto va detrás de «{name}»"
        return {"part": "tambien_aparece_como", "texts": [name], "why": why}
    return {
        "part": "prompt",
        "texts": [f"El dato «{label}» también aparece como «{name}»."],
        "why": f"En todos los ejemplos el valor correcto va detrás de «{name}»",
    }

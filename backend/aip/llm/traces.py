"""Segunda mirada a lo que ha quedado vacío: ¿de verdad no está, o no se ha entendido?

No propone valores ni depende del modelo. Busca en el texto palabras que hablen del dato y, si las
encuentra, deja la frase para que una persona la lea antes de pedírselo al bróker.
"""

import re
from collections.abc import Sequence

from ..contracts import Evidence, Gap
from ..documents.formats import FOOTER, HEADING, formats_of
from .mock import ALIASES
from .schemas import FieldSpec, is_blank, specs_of

# De qué se habla cuando se habla de cada dato. Mejor de más: un indicio falso solo cuesta una mirada.
WORDS = {
    "tomador": r"a nombre de|razón social|solicitante|titular|asegurad[oa] es\b|\bS\.?[LA]\.?U?\.?(?!\w)",
    "asegurado": r"a nombre de|razón social|titular",
    "nif": r"\b[A-Z]?-?\d{7,8}-?[A-Z]?\b|identificación fiscal|\bN\.?I\.?F\b|\bC\.?I\.?F\b|\bD\.?N\.?I\b",
    "actividad": r"se dedica|negocio|destinad[oa] a|\bactividad",
    "direccion": r"\b(?:calle|avenida|avda|plaza|paseo|polígono|carretera|ctra|domicilio)\b|\bc/"
    r"|\b(?:situad|ubicad)[oa]\b",
    "anio_construccion": r"\bconstru[iy]\w+|\bedificad[oa]|\blevant[óa]\w*|(?<![/\d.])(?:19|20)\d{2}(?![/\d.])",
    "cubierta": r"cubierta|tejado|techumbre|\btecho",
    "proteccion": r"rociador|extintor|\bBIEs?\b|hidrante|contra (?:el fuego|incendios)|detector",
    "suma_asegurada": r"\d\s*(?:€|EUR\b|euros)|suma asegurada|capital(?:es)? asegurad",
    "capital": r"\d\s*(?:€|EUR\b|euros)|capital asegurad",
    "edad": r"\baños de edad\b|\bedad\b|\bnacid[oa]|\bnacimiento|\b\d{2} años\b",
    "profesion": r"\btrabaj|\bprofesi|\boficio|\bemplead[oa]|\bocupaci|\bautónom[oa]|\bjubilad[oa]",
    "fumador": r"\b(?:ex)?fum(?:a|o|ó)\w*|tabaco|tabaquismo|cigarr|nicotina|\bvape",
    "imc": r"masa corporal|\bIMC\b|\d\s*kg\b|\bpes[ao]\b|\bmide\b|estatura",
    "antecedentes": r"enfermedad|\boperad[oa]|cirugía|\bintervenid[oa]|medicación|diagn[oó]stic|alergi"
    r"|hipertens|diabet|\bpadec|\btratamiento",
    "poliza": r"\bPOL-|n\.?º de (?:póliza|contrato)|\bcontrato n",
    "fecha": r"\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\b(?:ayer|anoche|el pasado)\b|\d de (?:enero|febrero|marzo|abril"
    r"|mayo|junio|julio|agosto|septiembre|octubre|noviembre|diciembre)",
    "tipo": r"\bincendi|\brobo|\bfuga|\bagua\b|\brotura|\bdaños",
    "factura": r"factura",
    "importe": r"\d\s*(?:€|EUR\b|euros)",
    "beneficiario": r"\b(?:pagar|abonar|ingresar) a\b|beneficiari|titular de la cuenta",
    "iban": r"\bES\d{2}|cuenta (?:bancaria|corriente|de abono)",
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


def explain_gaps(
    kind: str, fields: dict[str, Evidence], pages: list[str], specs: Sequence[FieldSpec] | None = None
) -> dict[str, Evidence]:
    specs = specs_of(kind) if specs is None else specs
    out = dict(fields)
    for spec in specs:
        if out[spec.name].gap == Gap.ABSENT:
            out[spec.name] = _look(kind, spec, pages, specs)
    return out


def mentioned(
    kind: str, names: list[str], pages: list[str], specs: Sequence[FieldSpec] | None = None
) -> list[str]:
    """Datos de los que habla el texto. No dice cuánto valen."""
    # En un correo caben varios datos en la misma frase: cada nombre empieza un renglón.
    specs = specs_of(kind) if specs is None else specs
    every = "|".join(_names(s) for s in specs)
    pages = [re.sub(rf"(?i)(?<!\w)(?=(?:{every})\s*:)", "\n", page) for page in pages]
    wanted = [s for s in specs if s.name in names]
    return [s.name for s in wanted if _look(kind, s, pages, specs).gap == Gap.UNCLEAR]

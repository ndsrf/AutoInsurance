"""Motor que aplica el paquete de reglas de una Compañía a los datos de un Expediente (ADR 014).

No conoce ninguna Compañía. Recibe datos ya comprobados y dice qué criterios saltan y qué precio sale. Los
controles que ningún paquete puede quitar están en `company.py`, por encima de esto.
"""

import math
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from typing import Any

from ..contracts import Fit, Rating
from ..money import euros
from ..rulebook import (
    PLACEHOLDER,
    Condition,
    Covers,
    Example,
    Fact,
    Package,
    Price,
    Rule,
    Step,
    is_claims,
    is_cover,
    line_of,
)
from .fitting import says

COMPARE = {
    "<": lambda a, b: a < b,
    "<=": lambda a, b: a <= b,
    ">": lambda a, b: a > b,
    ">=": lambda a, b: a >= b,
    "=": lambda a, b: a == b,
    "!=": lambda a, b: a != b,
}


@dataclass
class Data:
    """Lo que se sabe de un Expediente. `unknown` dice por qué falta un dato que debería constar."""

    values: dict[str, Any]
    unknown: dict[str, str] = field(default_factory=dict)
    alternatives: dict[str, str] = field(default_factory=dict)  # si un texto no se reconoce, prueba con este
    # Campos propios: los que no se aplican a este riesgo, y los que faltan y se cobran como dice la Compañía.
    not_applicable: set[str] = field(default_factory=set)
    surcharged: set[str] = field(default_factory=set)
    # Lo que ha entendido el agente de Encaje de cada texto. Sin ello, un texto habla de lo que lleva escrito.
    fits: Mapping[str, Fit] = field(default_factory=dict)


@dataclass
class Fired:
    rule: Rule
    reason: str


@dataclass
class Verdict:
    """Todo lo que ha saltado, sin decidir todavía."""

    rating: Rating | None = None
    fired: list[Fired] = field(default_factory=list)
    limits: list[str] = field(default_factory=list)  # límites automáticos superados
    unknown: list[str] = field(default_factory=list)  # datos que las reglas usan y no constan

    def of(self, then: str) -> list[Fired]:
        return [f for f in self.fired if f.rule.entonces == then]

    def reviews(self) -> list[str]:
        return list(dict.fromkeys([*self.unknown, *self.limits, *(f.reason for f in self.of("revisar"))]))

    def outcome(self) -> str:
        """La más estricta gana."""
        for then in ("rechazar", "no_renovar", "siu", "cambiar"):
            if self.of(then):
                return then
        return "revisar" if self.reviews() else "aprobar"


def _show(fact: Fact, value: Any) -> str:
    if fact.type == "dinero":
        return euros(float(value), 0)
    if fact.type == "proporcion":
        return f"{value:.0%}"
    if isinstance(value, bool):
        return "sí" if value else "no"
    return f"{value:g}" if isinstance(value, int | float) else str(value)


def _word(c: Condition, value: Any, fits: Mapping[str, Fit]) -> str | None:
    fit = fits.get(c.dato)
    return next((w for w in c.valor if says(w, value, fit)), None) if isinstance(c.valor, list) else None


def holds(c: Condition, value: Any, fits: Mapping[str, Fit] | None = None) -> bool:
    if c.op == "contiene":
        return _word(c, value, fits or {}) is not None
    if c.op == "en":
        return isinstance(c.valor, list) and value in c.valor
    return COMPARE[c.op](value, c.valor)


def _reason(rule: Rule, facts: dict[str, Fact], data: Data, met: list[Condition]) -> str:
    def fill(name: str) -> str:
        if name == "limite":
            numeric = [c for c in [*met, *rule.conditions()] if type(c.valor) is float]
            return _show(facts[numeric[0].dato], numeric[0].valor)
        if name == "coincide":
            return next(
                (w for c in met if c.op == "contiene" and (w := _word(c, data.values[c.dato], data.fits))), ""
            )
        value = data.values.get(name)
        return "sin dato" if value is None else _show(facts[name], value)

    return PLACEHOLDER.sub(lambda m: fill(m[1]), rule.motivo)


def fire(rule: Rule, facts: dict[str, Fact], data: Data) -> tuple[Fired | None, list[str]]:
    """El criterio, si salta. Si un dato que falta podría hacerlo saltar, por qué falta."""

    def check(c: Condition) -> bool | None:
        if c.dato in data.not_applicable:
            return False
        value = data.values.get(c.dato)
        return None if value is None else holds(c, value, data.fits)

    every = [(c, check(c)) for c in rule.si]
    some = [(c, check(c)) for c in rule.si_alguna]
    if any(r is False for _, r in every) or (some and all(r is False for _, r in some)):
        return None, []
    sure = all(r for _, r in every) and (not some or any(r for _, r in some))
    if sure:
        met = [c for c, r in [*every, *some] if r]
        return Fired(rule, _reason(rule, facts, data, met)), []
    return None, [data.unknown[c.dato] for c, r in [*every, *some] if r is None and c.dato in data.unknown]


def unclassified(fact: Fact) -> str:
    return f"{fact.label} sin clasificar en la tarifa"


# --- Precio ----------------------------------------------------------------------------------
def _value(step: Step, fact: Fact, data: Data) -> float | None:
    """El valor de un paso, o None si el dato no consta o no se reconoce."""
    value = data.values.get(fact.name)
    if value is None:
        return None
    if step.tramos is not None:
        return next((b.vale for b in step.tramos if value < b.menor_que), step.resto)
    if step.por_cada_uno is not None:
        return 1 + step.por_cada_uno * value
    if step.valores is None:
        return float(value)  # la tasa es el propio dato
    if fact.type == "texto":
        for text in (value, data.alternatives.get(fact.name)):
            fit = data.fits.get(fact.name)
            if text and (found := next((v.vale for v in step.valores if says(v.es, text, fit)), None)):
                return found
        return step.resto
    named = ("sí" if value else "no") if isinstance(value, bool) else value
    return next((v.vale for v in step.valores if v.es == named), step.resto)


def price(rules: Price, facts: dict[str, Fact], data: Data) -> tuple[Rating, list[str]]:
    """La prima y los datos que se han supuesto para calcularla. Si hay alguno, decide una persona."""
    steps, assumed, load, classified = [], [], [], True
    for s in rules.pasos:
        if s.fijo is not None:
            steps.append({"label": s.nombre, "factor": round(s.fijo, s.decimales or 4)})
            continue
        fact = facts[s.dato or ""]
        if fact.name in data.not_applicable:
            continue
        found = _value(s, fact, data)
        if found is None:
            # `problems` exige este valor para todo dato que puede faltar.
            assert s.si_no_consta is not None, s.nombre
            found = s.si_no_consta
            if fact.name not in data.surcharged:
                classified = classified and fact.type != "texto"
                assumed.append(data.unknown.get(fact.name) or unclassified(fact))
        if s.tasa_por_mil:
            label = f"{s.nombre} ({round(found, 6):g} por mil)"
            steps.append({"label": label, "factor": round(found / 1000, s.decimales or 6)})
        else:
            steps.append({"label": s.nombre, "factor": round(found, s.decimales or 4)})
            load.append(steps[-1]["factor"])
    premium = float(data.values.get(rules.base) or 0) * math.prod(s["factor"] for s in steps)
    risk = math.prod(load)
    profile = (
        "alto" if risk >= rules.perfil.alto_desde else "medio" if risk >= rules.perfil.medio_desde else "bajo"
    )
    rating = Rating(
        premium=round(max(premium, rules.prima_minima), 2),
        classified=classified,
        risk_profile=profile,
        breakdown=steps,
    )
    return rating, assumed


def with_steps(rating: Rating, steps: list[dict[str, Any]], minimum: float) -> Rating:
    """La prima con más pasos, sin bajar de la mínima."""
    premium = max(rating.premium * math.prod(s["factor"] for s in steps), minimum)
    return rating.model_copy(update={"premium": round(premium, 2), "breakdown": [*rating.breakdown, *steps]})


# --- Todo junto ---------------------------------------------------------------------------------
LIMITED = {
    "suplementos": ("suma_nueva", "Nueva suma asegurada por encima del límite automático ({})"),
    "siniestros": ("importe_a_pagar", "Importe por encima del límite automático ({})"),
    "pagos": ("importe", "Importe superior al umbral automático ({})"),
}


def _limited(section: str, package: Package) -> tuple[str, str]:
    if is_cover(section):
        total = package.section(section).suma
        return total.campo, total.etiqueta + " por encima del límite automático ({})"
    return LIMITED["siniestros" if is_claims(section) else section]


def _over(section: str, package: Package, data: Data) -> list[str]:
    terms = package.section(section).condiciones
    if section == "primas":
        off = data.values["importe_recibido"] - data.values["importe_esperado"]
        if data.values["diferencia"] <= terms.tolerancia:
            return []
        return [f"Descuadre de {euros(off, signed=True)} respecto a la prima del PAS"]
    if section == "renovaciones":
        moved = data.values.get("variacion_prima")
        if moved is None or abs(moved) <= terms.variacion_automatica:
            return []
        return [
            f"La prima cambia un {moved:+.0%}, por encima del límite automático ({terms.variacion_automatica:.0%})"
        ]
    name, text = _limited(section, package)
    value = data.values.get(name)
    if value is not None and float(value) > terms.automatico_hasta:
        return [text.format(euros(terms.automatico_hasta, 0))]
    return []


def judge(
    section: str, package: Package, data: Data, complete: bool = True, covers: Covers | None = None
) -> Verdict:
    """Aplica una sección del paquete. Sin todos los datos (`complete`) no hay precio.

    `covers`: las que el bróker ha pedido quitar o añadir. Los criterios ven la prima con ese cambio."""
    out, rules, facts = Verdict(), package.section(section), package.facts(section)
    if is_cover(section):
        if complete:
            out.rating, out.unknown = price(rules.prima, facts, data)
            if covers and (steps := rules.condiciones.cover_steps(covers)):
                out.rating = with_steps(out.rating, steps, rules.prima.prima_minima)
            data = replace(data, values={**data.values, "prima": out.rating.premium})
        else:
            # Lo que falta fuera del documento se dice igual: la prima lo va a necesitar.
            used = [s.dato for s in rules.prima.pasos if s.dato]
            out.unknown = [data.unknown[d] for d in used if d in data.unknown]
    out.limits = _over(section, package, data)
    for rule in rules.criterios:
        fired, missing = fire(rule, facts, data)
        out.unknown += missing
        if fired:
            out.fired.append(fired)
    out.unknown = list(dict.fromkeys(out.unknown))
    return out


def priced_fields(section: str, package: Package) -> set[str]:
    """Campos del documento sin los que no hay prima."""
    price = package.section(section).prima
    names = {price.base, *(s.dato for s in price.pasos if s.dato)}
    facts = package.facts(section)
    return {source for n in names for source in facts[n].sources}


def used_fields(section: str, package: Package) -> set[str]:
    """Campos del documento de los que dependen las reglas de esta Compañía. Nadie los apunta aparte."""
    facts = package.facts(section)
    names = {c.dato for r in package.section(section).criterios for c in r.conditions()}
    names |= {c.dato for f in package.own_fields(section) for c in f.solo_si}
    used = {source for n in names for source in facts[n].sources}
    return used | (priced_fields(section, package) if is_cover(section) else set())


def own_data(
    section: str,
    package: Package,
    values: dict[str, Any],
    doubtful: set[str] | None = None,
    fits: Mapping[str, Fit] | None = None,
) -> Data:
    """Los campos propios de la Compañía: su valor, por qué falta o por qué no hace falta.

    `doubtful`: los que quizá estén en el documento sin haberse entendido. Esos no se cobran como si faltaran."""
    out, fields = Data({}), {f.id: f for f in package.own_fields(section)}

    def used(name: str) -> Any:
        """El valor de un dato como lo usan las reglas."""
        raw = values[name]
        fit = (fits or {}).get(name)
        return fields[name].value(raw, lambda w: says(w, raw, fit)) if name in fields else raw

    for f in fields.values():
        met = [None if values.get(c.dato) is None else holds(c, used(c.dato), fits) for c in f.solo_si]
        if not all(met):
            out.not_applicable.add(f.id)  # si no se sabe, falta un dato que sí se pide
        elif values.get(f.id) is not None:
            out.values[f.id] = used(f.id)
        elif f.si_falta == "recargo" and f.id not in (doubtful or ()):
            out.surcharged.add(f.id)
        elif f.si_falta not in ("pedir", "si_se_usa"):  # lo que se pide ya consta como duda del documento
            out.unknown[f.id] = f"No consta: {f.etiqueta}"
    return out


def derived(section: str, package: Package, values: dict[str, Any]) -> dict[str, Any]:
    """Los datos calculados que ya se pueden calcular."""
    if not is_cover(section):
        return {}
    found = {d.id: d.value(values) for d in package.section(section).calculados}
    return {k: v for k, v in found.items() if v is not None}


def prices_by(section: str, package: Package, fact: str) -> Step | None:
    return next((s for s in package.section(section).prima.pasos if s.dato == fact), None)


# --- Casos de la Compañía -----------------------------------------------------------------------------
def try_example(section: str, package: Package, case: Example) -> dict[str, Any]:
    """Un caso del paquete, con sus datos escritos a mano: aquí no hay documento ni IA."""
    values = dict(case.datos)
    if section == "primas":
        values["diferencia"] = round(abs(values["importe_recibido"] - values["importe_esperado"]), 2)
    values |= {k: v for k, v in derived(section, package, values).items() if k not in values}
    facts = package.facts(section)
    own = own_data(section, package, values)
    # Lo que no se escribe en el caso no consta. Tampoco en un Expediente es siempre una duda.
    silent = {"prima", *(package.silent(section) if is_cover(section) else ())}
    absent = {n: f"No consta: {f.label}" for n, f in facts.items() if n not in values and n not in silent}
    for n in own.not_applicable | own.surcharged:
        values.pop(n, None)
        absent.pop(n, None)
    steps = package.section(section).prima.pasos if is_cover(section) else []
    wanted = [f.id for f in package.own_fields(section) if f.si_falta in ("pedir", "si_se_usa")]
    missing = [
        facts[s.dato].label
        for s in steps
        if s.dato in absent and (s.si_no_consta is None or s.dato in wanted)
    ]
    data = Data(values, absent if is_cover(section) else {}, {}, own.not_applicable, own.surcharged)
    verdict = judge(section, package, data, complete=not missing)
    verdict.unknown += [m for m in (f"No consta: {x}" for x in missing) if m not in verdict.unknown]
    premium = verdict.rating.premium if verdict.rating else None
    ok = verdict.outcome() == case.esperado.decision
    if case.esperado.prima is not None:
        ok = ok and premium is not None and abs(premium - case.esperado.prima) < 0.005
    return {
        "id": case.id,
        "section": section,
        "title": case.titulo,
        "expected": case.esperado.decision,
        "got": verdict.outcome(),
        "premium_expected": case.esperado.prima,
        "premium": premium,
        "fired": [f.rule.id for f in verdict.fired],
        "reasons": [f.reason for f in verdict.fired if f.rule.entonces != "revisar"] + verdict.reviews(),
        "ok": ok,
    }


def untried(package: Package, active: Package | None = None) -> list[str]:
    """Lo que ningún caso prueba: una sección entera o, en un Ramo, también cada criterio.

    Con `active`, un criterio que ya rige sin caso y no cambia no cuenta: no impide aprobar otra cosa."""
    known = set(untried(active)) if active else set()
    out = []
    for name, label in package.sections().items():
        section = package.section(name)
        if name in ("herramientas", "integraciones"):  # se prueban preguntándoles
            continue
        if not section.pruebas.casos:
            out.append(label)
        elif line_of(name):
            tried = [try_example(name, package, c) for c in section.pruebas.casos]
            if not any(t["got"] == "aprobar" for t in tried):
                out.append(f"{label}: ningún caso acaba aprobado")
            fired = {rule for t in tried for rule in t["fired"]}
            same = active.section(name).criterios if active and name in active.sections() else []
            missing = [(f"{label}: criterio «{r.id}»", r) for r in section.criterios if r.id not in fired]
            out += [what for what, r in missing if not (what in known and r in same)]
    return out

"""Con qué palabras de las reglas encaja lo que escribe el bróker (ADR 021).

Las reglas nombran cosas: «pirotecnia», «oficina», «agua». El agente de Encaje dice cuáles describe un texto. Aquí se
decide qué se le pregunta y qué se hace si lo que entiende no es lo que está escrito.
"""

from collections.abc import Iterable, Mapping
from typing import Any

from ..contracts import Decision, Fit, Route
from ..rulebook import Package, is_claims

Fits = Mapping[str, Fit]
PROPOSED = {
    Route.AUTO_REJECT: "Propuesta de rechazo. ",
    Route.SIU: "Propuesta de derivación a SIU. ",
    Route.HUMAN_REVIEW: "",
}


def of(raw: Mapping[str, Any] | None) -> dict[str, Fit]:
    """Como se guardan en el Expediente."""
    return {name: Fit.model_validate(f) for name, f in (raw or {}).items()}


def says(word: str, text: Any, fit: Fit | None = None) -> bool:
    """Si el texto habla de eso. Lo que nadie ha preguntado al agente se busca tal cual."""
    if fit is None or fit.terms is None or fit.text != str(text) or word not in fit.asked:
        return word.lower() in str(text).lower()
    return word in fit.terms


def vocabulary(section: str, package: Package) -> dict[str, list[str]]:
    """Las palabras con las que las reglas de una sección miran cada texto del bróker."""
    rules = package.section(section)
    found = [w for r in rules.criterios for w in _words(r.conditions())]
    groups: list[tuple[str, str]] = []
    if is_claims(section):
        terms, plain = rules.condiciones, {"tipo"}
        found += [("tipo", t.tipo) for t in getattr(terms, "tipos", None) or terms.cobertura_por_tipo]
    else:
        own = package.own_fields(section)
        plain = {f.id for f in own if f.tipo == "texto" and not f.agrupa}
        found += [w for f in own for w in _words(f.solo_si)]
        found += [(s.dato or "", v.es) for s in rules.prima.pasos for v in s.valores or []]
        # De un campo agrupado, lo que se mira en el texto son las palabras de cada grupo.
        groups = [(f.id, w) for f in own if f.agrupa for g in f.agrupa.grupos for w in (*g.si_dice, *g.salvo)]
    out: dict[str, list[str]] = {}
    for name, word in [*(x for x in found if x[0] in plain), *groups]:
        if word not in out.setdefault(name, []):
            out[name].append(word)
    return out


def labels(section: str, package: Package) -> dict[str, str]:
    return {name: fact.label for name, fact in package.facts(section).items()}


def _words(conditions: Iterable[Any]) -> list[tuple[str, str]]:
    return [
        (c.dato, w) for c in conditions if c.op == "contiene" and isinstance(c.valor, list) for w in c.valor
    ]


def questions(words: Mapping[str, list[str]], values: Mapping[str, Any], known: Fits) -> dict[str, Fit]:
    """Lo que falta por preguntar. Lo que ya es una de las palabras no necesita que nadie lo entienda."""
    out = {}
    for name, asked in words.items():
        text = str(values.get(name) or "").strip()
        if not text or text.lower() in {w.lower() for w in asked}:
            continue
        old = known.get(name)
        if old and old.terms is not None and old.text == values[name] and set(asked) <= set(old.asked):
            continue
        out[name] = Fit(text=str(values[name]), asked=asked)
    return out


def _named(words: Iterable[str]) -> str:
    return ", ".join(f"«{w}»" for w in words)


def _doubt(label: str, fit: Fit) -> str | None:
    """En qué no coinciden lo que entiende el agente y lo que está escrito."""
    if fit.terms is None:
        return f"{label}: la IA no ha podido decir si «{fit.text}» encaja con las reglas"
    written = [w for w in fit.asked if w.lower() in fit.text.lower()]
    more, less = [w for w in fit.terms if w not in written], [w for w in written if w not in fit.terms]
    if more:
        return f"{label}: la IA entiende «{fit.text}» como {_named(more)}, y no está escrito así"
    if less:
        return f"{label}: «{fit.text}» nombra {_named(less)}, pero la IA no entiende que lo sea"
    return None


def agree(said: Decision, written: Decision, same: bool, fits: Fits, labels: Mapping[str, str]) -> Decision:
    """Lo que se decide con lo que entiende el agente (`said`) y con las palabras tal cual (`written`).

    Si las dos lecturas llevan a lo mismo (`same`), se sigue. Si no, o si nadie ha contestado, decide una persona: ni la IA ni
    una coincidencia de letras bastan para aprobar, rechazar o cobrar otra cosa."""
    if same and all(f.terms is not None for f in fits.values()):
        return said
    doubts = [d for name, f in fits.items() if (d := _doubt(labels.get(name, name), f))]
    reasons = [PROPOSED[said.route] + r for r in said.reasons if said.route in PROPOSED]
    if written.route in PROPOSED:
        reasons += [f"Por sus palabras: {r}" for r in written.reasons if r not in said.reasons]
    return Decision(route=Route.HUMAN_REVIEW, reasons=list(dict.fromkeys([*doubts, *reasons])))

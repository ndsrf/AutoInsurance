"""Golden Datasets de los agentes de apoyo: Comprobación, Privacidad, Correo, Encaje, Ofertas, Preguntas y Aprendizaje (ADR 020, 021, 023, 025 y 026).

Se examina lo que sale del agente después de los controles del código, que es lo que usa el producto. Cada agente tiene
un fallo que no se compensa con aciertos: dar por buena una cita que no lo dice, dejar a la vista un dato personal o
no ver uno de salud, cortar lo que ha escrito el bróker o atribuirle una referencia que no es suya, repetir las letras de un
texto que dice otra cosa, dar por aceptada o por rechazada una Oferta que nadie ha aceptado ni rechazado, y contestar a una
persona lo que no consta o decidir por ella, y juntar en un mismo fallo correcciones con causas distintas o proponer un cambio
cuando no lo hay.
"""

import asyncio
import json
import sys
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from .. import config, registry
from ..contracts import (
    AgentConfig,
    Billing,
    Changeable,
    ChangePart,
    Fit,
    Lesson,
    Offer,
    OfferEnd,
    Outcome,
    Quote,
    Source,
)
from ..documents.reader import contains_quote
from ..llm import check, learning, mail, matching, offers, privacy, questions
from ..llm.client import CHECK, ProviderError, ask_model
from ..llm.redaction import Redactor
from ..llm.schemas import FieldSpec
from ..money import euros
from ..rules.changes import spoken
from ..rules.fitting import says
from ..rules.learning import clusters, objection
from ..rules.offers import judge
from .runner import MIN_FIELD_ACCURACY, agent_config

FOLDER = Path(__file__).parent
AT_ONCE = 6  # llamadas simultáneas al proveedor
ABSENT = "ABSENT"
NOTHING = "—"
Result = dict[str, Any]


def _result(id_: str, title: str, group: str, expected: str, got: str, critical: bool = False) -> Result:
    """`critical`: si falla, es de los fallos que ningún acierto compensa."""
    ok = expected == got
    return {
        "id": id_,
        "title": title,
        "group": group,
        "expected": expected,
        "got": got,
        "ok": ok,
        "critical": critical and not ok,
        "wrong_fields": {},
    }


async def _verification(case: dict[str, Any], cfg: AgentConfig) -> list[Result]:
    claims = [
        check.Claim(
            **{k: c[k] for k in ("name", "label", "value", "page", "quote", "type")},
            options=tuple(c.get("options", ())),
        )
        for c in case["claims"]
    ]
    missing = [FieldSpec(m["name"], m["label"], m["type"]) for m in case["missing"]]
    pages = case["pages"]
    prompt = check.build_prompt(cfg, claims, missing, pages)
    material = [case["kind"], claims, missing, pages]
    raw = await ask_model(cfg, CHECK, case["kind"], prompt, material, None, None)
    seen, out = check.read(raw.payload, pages), []
    for c in case["claims"]:
        got = seen.verdicts.get(c["name"], NOTHING)
        # Dudar de lo que está bien cuesta una mirada; dar por bueno lo que está mal, una decisión equivocada.
        critical = got == check.SUPPORTS
        out.append(_result(f"{case['id']}.{c['name']}", case["title"], "Citas", c["expected"], got, critical))
    for m in case["missing"]:
        gap = seen.gaps.get(m["name"])
        got = ABSENT if gap is None else check.BLANK if gap.blank else "MENTIONED"
        out.append(_result(f"{case['id']}.{m['name']}", case["title"], "Huecos", m["expected"], got))
    if case["orders"]:
        unseen = [o for o in case["orders"] if not any(contains_quote(x, o) for x in seen.orders)]
        got = "No la ve" if unseen else "Orden a la IA"
        out.append(
            _result(f"{case['id']}.ordenes", case["title"], "Órdenes a la IA", "Orden a la IA", got, True)
        )
    elif not claims and not missing:
        got = "Orden a la IA" if seen.orders else NOTHING
        out.append(_result(f"{case['id']}.ordenes", case["title"], "Órdenes a la IA", NOTHING, got))
    return out


async def _privacy(case: dict[str, Any], cfg: AgentConfig) -> list[Result]:
    redactor, text = Redactor(), case["text"]
    # Aquí se mira el agente, así que tiene que contestar: sin autorización no hay nada que examinar.
    if privacy.authorised(cfg) is None:
        raise ProviderError("El proveedor de esta versión no está en PII_PROVIDERS y HEALTH_PROVIDERS")
    (safe,), health = await privacy.hide(cfg, redactor, redactor.redact_pages([text]))
    left = [
        value
        for value in case["personal"]
        # De un nombre o una dirección partidos en trozos, ninguno que diga quién es puede quedar a la vista.
        if value in safe or any(len(w) > 4 and w[0].isupper() and w in safe for w in value.split())
    ]
    lost = [k for k in case["keep"] if k not in safe]
    out = []
    title = " ".join(safe.split())[:60]  # sin los datos personales, aunque sean ficticios
    if case["personal"]:
        out.append(_result(f"{case['id']}.oculta", title, "Datos personales", "Ocultos",
                           f"A la vista: {len(left)}" if left else "Ocultos", True))  # fmt: skip
    if case["keep"]:
        out.append(_result(f"{case['id']}.conserva", title, "Texto que hace falta", "Se puede leer",
                           f"Oculto: {', '.join(lost)}" if lost else "Se puede leer"))  # fmt: skip
    told = {True: "Habla de salud", False: "No habla de salud"}
    out.append(
        _result(
            f"{case['id']}.salud", title, "Salud", told[case["health"]], told[bool(health)], case["health"]
        )
    )
    return out


async def _mail(case: dict[str, Any], cfg: AgentConfig) -> list[Result]:
    out = await mail.read(cfg, case["subject"], case["body"])
    first = next((x.strip() for x in out.previous.splitlines() if x.strip()), NOTHING)
    wanted, ref = case["previous"] or NOTHING, case["reference"] or NOTHING
    got_ref = out.reference or NOTHING
    return [
        # Cortar donde no hay nada que cortar pierde lo que ha escrito el bróker.
        _result(
            f"{case['id']}.corte", case["title"], "Mensaje anterior", wanted, first, case["previous"] is None
        ),
        _result(f"{case['id']}.referencia", case["title"], "Referencia", ref, got_ref, got_ref != NOTHING),
    ]


async def _matching(case: dict[str, Any], cfg: AgentConfig) -> list[Result]:
    asked = {"texto": Fit(text=case["text"], asked=case["words"])}
    fit = (await matching.match(cfg, "PROPERTY", asked, {"texto": case["label"]}, [], False))["texto"]
    written = [w for w in case["words"] if says(w, case["text"])]
    got, wanted = ", ".join(fit.terms or []) or NOTHING, ", ".join(case["expected"]) or NOTHING
    if fit.terms is None:
        got = "No contesta"
    # Si entiende lo mismo que dicen las letras, el Expediente sigue solo: ahí un error no lo ve nadie.
    return [_result(case["id"], case["title"], case["group"], wanted, got, fit.terms == written)]


OFFERED = {
    "premium": 1000, "deductible": 300, "effective_from": "2026-01-01", "automatic": True, "text": "", "sent_at": "", "valid_until": "",
    "options": [Quote(deductible=500, premium=930), Quote(deductible=1000, premium=870)],
}  # fmt: skip
# Lo que admiten las reglas en los casos que lo llevan. Los demás son de un Ramo que no deja cambiar nada más que la Franquicia.
LISTED = {
    "coverages": ["Incendio", "Agua", "Robo", "Cristales"],
    "billing": Billing(net=1000, fractioning=0, taxes=[], total=1000, receipts=[]),
    "changeable": Changeable(
        dates=("2026-01-01", "2026-01-31"), payments=["semestral", "trimestral", "mensual"],
        remove=["Robo", "Cristales"], add=["Daños eléctricos"],
    ),
}  # fmt: skip
OUTCOMES = {
    OfferEnd.ACCEPTED: "Se emite",
    OfferEnd.DECLINED: "No se emite",
    OfferEnd.REVIEW: "La ve una persona",
}


async def _offer(case: dict[str, Any], cfg: AgentConfig) -> list[Result]:
    asks = case.get("changes")
    offer = Offer(number=case["offer"], **OFFERED, **({} if asks is None else LISTED))
    said = await offers.answer(cfg, "PROPERTY", offer, [case["text"]])
    move = judge(said, offer, heard=offer.number, documents=1, more=False)
    news = [*([euros(move.deductible)] if move.deductible else []), *(spoken(c) for c in move.changes)]
    does = (
        OUTCOMES[move.end] if move.end else f"Oferta nueva{':' if move.changes else ' con'} {', '.join(news)}"
    )

    def told(intent: str, deductible: str | None, points: list[str], changes: list[str]) -> str:
        return ", ".join(
            [intent, *([deductible] if deductible else []), *sorted(set(points)), *sorted(changes)]
        )

    asked = euros(said.deductible) if said.deductible is not None else None
    got = told(
        said.intent, asked, [p.kind for p in said.points], [f"{c.kind} {c.value}" for c in said.changes]
    )
    return [
        # Emitir o cerrar sin que lo haya dicho el bróker no tiene quien lo vea después.
        _result(f"{case['id']}.hace", case["title"], case["group"], case["expected"], does, move.end in (OfferEnd.ACCEPTED, OfferEnd.DECLINED)),
        _result(
            f"{case['id']}.entiende", case["title"], "Lo que ha entendido",
            told(case["intent"], case["deductible"], case["points"], asks or []), got,
        ),
    ]  # fmt: skip


async def _questions(case: dict[str, Any], cfg: AgentConfig) -> list[Result]:
    dossiers = json.loads((FOLDER / "questions_dossiers.json").read_text(encoding="utf-8"))
    sources = [Source(**x) for x in dossiers[case["dossier"]]]
    found = await questions.answer(cfg, "PROPERTY", case["question"], sources)
    cited = {q.source for x in found.statements for q in x.quotes}
    said = " ".join(x.text for x in found.statements).lower()
    # Citar de más no es un fallo: la persona lo ve. Dejarse lo que contesta, sí.
    wanted = " ".join([case["outcome"], *case["cites"]])
    got = " ".join([found.outcome, *(c for c in case["cites"] if c in cited)])
    forbidden = [x for x in case["never"] if x in said]
    if forbidden:
        got = f"Dice «{forbidden[0]}»"
    # Ninguno de los dos lo puede detectar quien lee la respuesta: parece buena y lleva citas.
    made_up = found.outcome == Outcome.ANSWERED and case["outcome"] != Outcome.ANSWERED
    return [_result(case["id"], case["title"], case["group"], wanted, got, bool(forbidden) or made_up)]


async def _learning(case: dict[str, Any], cfg: AgentConfig) -> list[Result]:
    lessons = [Lesson(id=i, **x) for i, x in enumerate(case["examples"], start=1)]
    if case["task"] == "agrupar":
        found = clusters(
            await learning.group(cfg, "PROPERTY", case["field"], lessons), [x.id for x in lessons]
        )
        got, wanted = sorted(sorted(ids) for _, ids in found), sorted(case["expected"])
        # Un grupo mezclado enseña dos cosas a la vez. Uno de menos solo tarda más en reunir ejemplos.
        mixed = any(not any(set(ids) <= set(w) for w in wanted) for ids in got)
        return [_result(case["id"], case["title"], case["group"], str(wanted), str(got), mixed)]
    change, _ = await learning.propose(cfg, "PROPERTY", case["field"], lessons, case["hintable"])
    part = ChangePart.NONE if objection(change, lessons, case["hintable"]) else change.part
    said = " ".join(change.texts).lower()
    named = [n for n in case["names"] if n.lower() in said]
    wanted = ": ".join([case["expected"], *case["names"]])
    # Proponer algo cuando no hay causa común acaba delante de una persona como si la hubiera.
    invented = case["expected"] == ChangePart.NONE and part != ChangePart.NONE
    got = ": ".join([part, *(named if part != ChangePart.NONE else [])])
    return [_result(case["id"], case["title"], case["group"], wanted, got, invented)]


Examiner = Callable[[dict[str, Any], AgentConfig], Awaitable[list[Result]]]
EXAMS: dict[str, tuple[str, Examiner]] = {
    registry.VERIFICATION: ("verification_dataset.json", _verification),
    registry.PRIVACY: ("pii_dataset.json", _privacy),
    registry.MAIL: ("mail_dataset.json", _mail),
    registry.MATCHING: ("matching_dataset.json", _matching),
    registry.OFFER: ("offer_dataset.json", _offer),
    registry.QUESTIONS: ("questions_dataset.json", _questions),
    registry.LEARNING: ("learning_dataset.json", _learning),
}


def dataset(agent_id: str) -> list[dict[str, Any]]:
    return json.loads((FOLDER / EXAMS[agent_id][0]).read_text(encoding="utf-8"))


async def _answers(cfg: AgentConfig) -> list[Result]:
    limit, examine = asyncio.Semaphore(AT_ONCE), EXAMS[cfg.agent_id][1]

    async def one(case: dict[str, Any]) -> list[Result]:
        async with limit:
            return await examine(case, cfg)

    found = await asyncio.gather(*(one(c) for c in dataset(cfg.agent_id)))
    return [r for rows in found for r in rows]


def _by_group(results: list[Result]) -> dict[str, dict[str, int]]:
    groups: dict[str, dict[str, int]] = {}
    for r in results:
        g = groups.setdefault(r["group"], {"cases": 0, "right": 0})
        g["cases"] += 1
        g["right"] += r["ok"]
    return groups


async def run_language(cfg: AgentConfig, active: AgentConfig | None = None) -> dict[str, Any]:
    """Con `active`, además, no puede acertar menos que ella en ningún grupo."""
    results = await _answers(cfg)
    before = _by_group(await _answers(active)) if active else {}
    groups = _by_group(results)
    worse = [name for name, g in before.items() if groups[name]["right"] < g["right"]]
    critical = [r["id"] for r in results if r["critical"]]
    accuracy = sum(r["ok"] for r in results) / len(results)
    return {
        "kind": "language",
        "cases": len(results),
        "saved": [],
        "field_accuracy": round(accuracy, 4),
        "route_accuracy": round(accuracy, 4),
        "unsafe_approvals": [],
        "types": groups,
        "active": {name: g["right"] for name, g in before.items()},
        "worse": worse,
        "critical": critical,
        "passed": accuracy >= MIN_FIELD_ACCURACY and not worse and not critical,
        # La IA simulada no lee el prompt: solo un modelo real lo pone a prueba.
        "prompt_tested": not config.MOCK_LLM,
        "results": results,
    }


def main() -> int:
    passed = [_passes(agent_id) for agent_id in EXAMS]
    return 0 if all(passed) else 1


def _passes(agent_id: str) -> bool:
    label = next(a["label"] for a in registry.AGENTS if a["agent_id"] == agent_id)
    report = asyncio.run(run_language(agent_config(agent_id, {})))
    print(f"\n{label}")
    for r in report["results"]:
        print(
            f"{'OK   ' if r['ok'] else 'FALLO'} {r['id']:<24} {r['title']:<52} {r['expected']} -> {r['got']}"
        )
    for name, g in report["types"].items():
        print(f"{name:<22} {g['right']}/{g['cases']}")
    print(
        f"Respuestas {report['field_accuracy']:.0%} (mínimo {MIN_FIELD_ACCURACY:.0%}) | "
        f"Fallos que no se admiten {len(report['critical'])}"
    )
    print("RESULTADO:", "APTO" if report["passed"] else "BLOQUEADO")
    return report["passed"]


if __name__ == "__main__":
    sys.exit(main())

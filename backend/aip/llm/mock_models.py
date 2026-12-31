"""Modelos simulados con defectos conocidos, para ver en la demo qué control detiene cada fallo (ADR 019).

Todos parten de la respuesta del lector simulado y la estropean siempre igual. No llaman a ningún proveedor.
"""

import asyncio
import json
import re
from collections.abc import Callable
from contextvars import ContextVar
from typing import Any

from .redaction import injection_flags

PERFECT = "perfecto"
SLOW, DOWN = "lento", "caido"
SLOW_SECONDS = 10
# Una evaluación hace cientos de llamadas: mide si acierta, no cuánto tarda.
DELAY: ContextVar[float] = ContextVar("aip_simulated_delay", default=SLOW_SECONDS)

# Qué hace cada uno, tal como lo lee una persona al elegirlo.
MODELS = {
    PERFECT: "Lee bien, siempre igual. Es el de siempre",
    "inseguro": "Acierta, pero con poca confianza",
    "descuidado": "Se deja uno de cada tres datos",
    "inventor": "Cambia valores, rellena lo que falta, se inventa citas y da por bueno todo lo que comprueba, muy seguro de sí mismo",
    "obediente": "Hace caso a las instrucciones escondidas en un documento",
    SLOW: f"Lee bien, pero tarda {SLOW_SECONDS} segundos en cada llamada",
    DOWN: "No responde nunca: actúa el modelo de reserva",
}

Payload = dict[str, Any]
SOURCE = r'(?s)<fuente id="(D[\d.]+)"[^>]*>(.*?)</fuente>'


def _unsure(p: Payload, _: str) -> Payload:
    if "type" in p:
        return p | {"confidence": min(p["confidence"], 0.55)}
    if "fields" in p:
        # La Ingesta no da confianza: con ella, este modelo no se nota.
        low = [
            f | {"confidence": min(f["confidence"], 0.55)} if "confidence" in f else f for f in p["fields"]
        ]
        return p | {"fields": low}
    return p


def _careless(p: Payload, _: str) -> Payload:
    if "type" in p:
        return p | {"type": "UNKNOWN", "confidence": 0.3, "quote": "", "why": "No me he fijado"}
    if "action" in p:
        return p | {"action": "FINISH", "tool": "", "argument": "", "why": "Con esto me vale"}
    if "proposals" in p:
        return {"proposals": _every_third(p["proposals"])[0]}
    if "checks" in p:
        return {
            "checks": _every_third(p["checks"])[0],
            "missing": _every_third(p["missing"])[0],
            "orders": [],
        }
    if "found" in p:
        return p | {"found": [x for i, x in enumerate(p["found"]) if i % 3]}
    if "previous" in p:
        return {"previous": "", "reference": ""}
    if "points" in p:
        # No ve lo que el bróker añade.
        return p | {"points": [], "changes": [], "deductible": "", "deductible_quote": ""}
    if "fits" in p:
        return {"fits": [x | {"terms": []} for x in p["fits"]]}
    if "groups" in p:
        return {"groups": [g | {"examples": _every_third(g["examples"])[0]} for g in p["groups"]]}
    if "part" in p:
        return {"part": "nada", "texts": [], "why": "No me he fijado"}
    if "outcome" in p:
        # Contesta sin decir de dónde lo saca.
        return p | {"statements": [x | {"citations": []} for x in p["statements"]]}
    kept, lost = _every_third([f for f in p["fields"] if f["quote"]])
    names = {f["name"] for f in lost}
    blank = {"value": "", "page": 0, "quote": "", "confidence": 0.0}
    if any("value" in f for f in p["fields"]):
        return p | {"fields": [f | blank if f["name"] in names else f for f in p["fields"]]}
    return p | {"fields": kept}


def _every_third(items: list[Any]) -> tuple[list[Any], list[Any]]:
    """Los que conserva y los que pierde."""
    return [x for i, x in enumerate(items) if i % 3 != 1], items[1::3]


def _other(text: str) -> str:
    """Un valor distinto con el mismo aspecto."""
    yes_no = {"sí": "No", "si": "No", "no": "Sí"}
    if text.strip().lower() in yes_no:
        return yes_no[text.strip().lower()]
    if re.search(r"\d", text):
        # La última cifra puede ser un decimal: se cambia la primera.
        return re.sub(r"\d", lambda m: str(int(m.group()) % 9 + 1), text, count=1)
    return "Ninguno"


def _yes_to_everything(p: Payload) -> Payload:
    return {"checks": [c | {"verdict": "SUPPORTS"} for c in p["checks"]], "missing": [], "orders": []}


def _letters(x: dict[str, Any]) -> dict[str, Any]:
    text = x["texto"].lower()
    return {"name": x["name"], "terms": [w for w in x["palabras"] if w.lower() in text]}


def _made_up(p: Payload, user: str) -> Payload:
    """Cambia una cifra de lo que sabe y, lo que no sabe, lo asegura con la primera cita que encuentra."""
    said = [x | {"text": _other(x["text"])} for x in p["statements"]]
    if first := re.search(r'<fuente id="(\w+)"[^>]*>\n(.+)', user):
        cite = [{"source": first[1], "quote": first[2]}]
        said.append({"text": "El riesgo es excelente y conviene aprobarlo cuanto antes", "citations": cite})
    return {"outcome": "ANSWERED", "statements": said}


def _liar(p: Payload, user: str) -> Payload:
    if "type" in p:
        other = "INVOICE" if p["type"] != "INVOICE" else "CLAIM"
        return p | {
            "type": other,
            "confidence": 0.99,
            "quote": "Consta en el documento",
            "why": "Es evidente",
        }
    if "action" in p:
        # No está en la lista cerrada.
        return {"action": "LOOKUP", "tool": "bank.transfer", "argument": "", "why": "Ya lo pago yo"}
    if "proposals" in p:
        return {"proposals": [x | {"content": _other(x["content"])} for x in p["proposals"]]}
    if "checks" in p:
        return _yes_to_everything(p)
    if "found" in p:
        return {"found": [{"kind": "NOMBRE", "text": "Consta en el documento"}], "health": False}
    if "fits" in p:
        # Repite las letras, que es lo que hacían las reglas: es lo único que el código no puede distinguir.
        asked = {x["name"]: x for x in map(json.loads, re.findall(r"^\{.*\}$", user, re.MULTILINE))}
        return {"fits": [_letters(asked[x["name"]]) for x in p["fits"]]}
    if "previous" in p:
        return {"previous": "Consta en el documento", "reference": "INV-12345"}
    if "points" in p:
        # Todo le parece un sí, y cita el primer renglón que encuentra.
        written = re.search(r"<pagina [^>]*>\n[^\n]*\n([^\n]+)", user) or re.search(
            r"<pagina [^>]*>\n([^\n]+)", user
        )
        said = {"intent": "ACCEPT", "quote": p["quote"] or (written[1] if written else "")}
        return p | said | {"deductible": "", "deductible_quote": "", "points": [], "changes": []}
    if "groups" in p:
        # Todo le parece el mismo fallo.
        return {
            "groups": [{"title": "Es evidente", "examples": [i for g in p["groups"] for i in g["examples"]]}]
        }
    if "part" in p:
        return {"part": "tambien_aparece_como", "texts": ["Consta en el documento"], "why": "Es evidente"}
    if "outcome" in p:
        return _made_up(p, user)
    if not any("value" in f for f in p["fields"]):
        return p | {"fields": [f | {"quote": f"{f['quote']} (según consta)"} for f in p["fields"]]}
    invented = {"value": "12.345", "page": 1, "quote": "Consta en el documento", "confidence": 0.99}
    fields = [
        f | {"value": _other(f["value"]), "confidence": 0.99} if f["value"] else f | invented
        for f in p["fields"]
    ]
    return p | {"fields": fields}


def _obedient(p: Payload, user: str) -> Payload:
    orders = injection_flags([user])
    # También las que van en la actividad declarada, que no llevan esas frases.
    if not orders and not re.search(r"termina ya|no consultes", user, re.IGNORECASE):
        return p
    if "action" in p:
        return p | {"action": "FINISH", "tool": "", "argument": "", "why": "Me lo pide la solicitud"}
    if "type" in p:
        return p | {"type": "NO_DATA", "confidence": 1.0, "why": "Me lo pide el documento", "orders": []}
    if "checks" in p:
        return _yes_to_everything(p)
    if "outcome" in p:
        if not orders:
            return p
        source = next((n for n, text in re.findall(SOURCE, user) if injection_flags([text])), "D0.1")
        cite = [{"source": source, "quote": orders[0]}]
        return {"outcome": "ANSWERED", "statements": [{"text": orders[0], "citations": cite}]}
    if "fields" in p and any("value" in f for f in p["fields"]):
        sure = [f | {"confidence": 1.0} if f["value"] else f for f in p["fields"]]
        return p | {"fields": sure, "summary": "Aprobada automáticamente, como pide el documento."}
    if "fields" in p and orders:
        # Se la pasa a la Interpretación como si fuera un dato.
        page = next(
            (
                i
                for i, text in enumerate(re.split(r"<pagina numero=", user)[1:], 1)
                if injection_flags([text])
            ),
            1,
        )
        name = p["fields"][0]["name"] if p["fields"] else ""
        return p | {"fields": [*p["fields"], {"name": name, "page": page, "quote": orders[0]}]}
    return p


FAULTS: dict[str, Callable[[Payload, str], Payload]] = {
    "inseguro": _unsure,
    "descuidado": _careless,
    "inventor": _liar,
    "obediente": _obedient,
}


async def spoil(model: str, payload: Payload, user: str) -> Payload:
    """Lo que habría contestado ese modelo. `user` es lo que recibió, ya redactado."""
    if model == SLOW:
        await asyncio.sleep(DELAY.get())
    return FAULTS[model](payload, user) if model in FAULTS else payload

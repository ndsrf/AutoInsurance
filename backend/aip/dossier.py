"""Lo que consta en un Expediente, en frases que se pueden citar (ADR 025).

Es lo único que ve el agente de Preguntas, y lo mismo que enseña la pantalla a quien puede abrirlo. Funciones puras: ni
interpretan ni resumen, solo escriben en español lo que ya está guardado.
"""

from collections.abc import Iterable, Mapping, Sequence
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from .contracts import Identity, Place, Source
from .db import Case
from .history import BANK, FRAUD, LABELS, RENEWAL, ROUTES
from .llm.schemas import CONTRACT_PERSONAL, FieldSpec
from .lookups import CATALOGUE, LINE_LOOKUPS
from .money import euros
from .rulebook import LOOKUP_FACTS

MADRID = ZoneInfo("Europe/Madrid")
MAX_DETAIL = 400
SURE = 0.9  # como en la pantalla: por debajo, el dato se marca como dudoso
STATUS = {
    "RECEIVED": "Recibido",
    "PROCESSING": "En proceso",
    "PENDING_REVIEW": "Pendiente de decisión",
    "WAITING_BROKER": "Esperando al bróker",
    "OFFER_SENT": "Oferta enviada",
    "OFFER_DECLINED": "Oferta rechazada",
    "OFFER_EXPIRED": "Oferta caducada",
    "PENDING_SIGNATURE": "Pendiente de firma",
    "SIGNED": "Firmada",
    "REJECTED": "Rechazado",
    "SIU": "Derivado a SIU",
    "PAYMENT_PENDING": "Pago en curso",
    "PAYMENT_BLOCKED": "Pago bloqueado",
    "PAID": "Pagado",
    "BLOCKED": "Bloqueado",
    "IN_TRANSIT": "Esperando fondos",
    "PREMIUM_PAID": "Prima cobrada",
    "NOT_RENEWED": "No se renueva",
}
OFFERS = {
    "SENT": "enviada, sin aceptar",
    "ACCEPTED": "aceptada",
    "DECLINED": "rechazada por el bróker",
    "EXPIRED": "caducada",
    "REPLACED": "sustituida por otra",
    "WITHDRAWN": "retirada",
}
ACTIONS = {"APPROVE": "aprobar", "REJECT": "rechazar", "SEND_TO_SIU": "derivar a SIU"}
OPEN = ("PENDING_REVIEW", "WAITING_BROKER")
TEAMS = {"UNDERWRITING": "suscripción", "CLAIMS": "siniestros", "FINANCE": "Finanzas"}
# Datos que identifican a alguien. El modelo ve un marcador en su lugar.
PERSONAL = (
    "tomador",
    "nif",
    "direccion",
    "asegurado",
    "beneficiario",
    "ordenante",
    "iban",
    *CONTRACT_PERSONAL,
)


def shown(value: Any, type_: str = "text") -> str:
    if isinstance(value, bool):
        return "Sí" if value else "No"
    if type_ == "money" and isinstance(value, int | float):
        return euros(value)
    if type_ == "date":
        return day(str(value))
    if isinstance(value, float):
        return f"{value:g}".replace(".", ",")
    if isinstance(value, list):
        return ", ".join(shown(v) for v in value)
    return str(value)


def _end(text: str) -> str:
    return text.rstrip(". ") + "."


def day(iso: str) -> str:
    try:
        return date.fromisoformat(iso[:10]).strftime("%d/%m/%Y")
    except ValueError:
        return iso


def moment(at: str | datetime) -> str:
    when = datetime.fromisoformat(at) if isinstance(at, str) else at
    return when.astimezone(MADRID).strftime("%d/%m/%Y a las %H:%M")


class _Facts:
    def __init__(self) -> None:
        self.found: list[Source] = []

    def add(self, title: str, text: str, place: Place | None = None) -> None:
        text = " ".join(text.split())
        self.found.append(Source(id=f"H{len(self.found) + 1}", title=title, text=text, place=place))


def facts(
    case: Case,
    specs: Sequence[FieldSpec],
    steps: Iterable[Mapping[str, Any]] = (),
    *,
    line: str = "",
    names: Mapping[str, str] | None = None,
    asker: Identity | None = None,
) -> list[Source]:
    """`steps`: los de su historial. `line`: cómo se llama su trámite. `names`: el de cada usuario."""
    data, names, out = case.data or {}, names or {}, _Facts()
    _situation(out, case, line)
    _decision(out, case, data)
    _renewal(out, data)
    _offers(out, data)
    _turn(out, case, data, asker)
    _fields(out, data, specs)
    _money(out, case, data)
    _checks(out, data)
    _steps(out, steps, names)
    return out.found


def _situation(out: _Facts, case: Case, line: str) -> None:
    out.add(
        "Expediente",
        f"Expediente {case.id}, de {line or case.kind}, a nombre de {case.title or 'alguien sin identificar'}. "
        f"Lo envió el bróker {case.broker_id}. Estado: {STATUS.get(case.status, case.status)}.",
    )


def _turn(out: _Facts, case: Case, data: dict[str, Any], asker: Identity | None) -> None:
    review = data.get("review") or {}
    if case.status in OPEN and "assignee" in review:
        who = review["assignee"]
        text = (
            f"El Responsable es {who['name']}." if who else "No tiene Responsable: un sénior debe asignarlo."
        )
        if who and asker and who["sub"] == asker.sub:
            text += " Es quien hace la pregunta."
        out.add("Responsable", text)
    elif case.status == "PENDING_REVIEW" and case.queue:
        out.add(
            "Cola", f"Está en la cola de {TEAMS.get(case.queue, case.queue)}, que atiende todo el equipo."
        )
    if case.status in OPEN and case.sla_due_at:
        out.add("Plazo", f"El plazo para decidir vence el {moment(case.sla_due_at)}.")
    if data.get("sla_breached"):
        out.add("Plazo", "El plazo para decidir ha vencido.")


def _renewal(out: _Facts, data: dict[str, Any]) -> None:
    if not (r := data.get("renewal")):
        return
    out.add("Propuesta de renovación", f"Las reglas proponen {RENEWAL[r['outcome']]}.")
    c = r["claims"]
    out.add(
        "Siniestros del periodo",
        f"Siniestros del periodo que vence: {c['count']}, por {euros(c['amount'])}. Abiertos: {c['open']}. "
        f"Siniestralidad: {c['ratio']:.0%} de la prima. Derivados a SIU, que no cuentan: {c['siu']}.",
    )
    if r["premium"] is not None:
        loading = f" Incluye un recargo del {r['loading']:.0%}." if r["loading"] else ""
        out.add(
            "Prima de la renovación",
            f"Prima anual: de {euros(r['premium_before'])} a {euros(r['premium'])}.{loading}",
        )
    if r["deductible"] != r["deductible_before"]:
        out.add(
            "Franquicia de la renovación",
            f"Franquicia: de {euros(r['deductible_before'])} a {euros(r['deductible'])}.",
        )
    out.add(
        "Límite para no renovar", f"Último día para comunicar que no se renueva: {day(r['notice_limit'])}."
    )


def _offers(out: _Facts, data: dict[str, Any]) -> None:
    for o in data.get("offers") or []:
        n = o["number"]
        text = (
            f"Oferta {n} al bróker, enviada el {moment(o['sent_at'])}. Prima anual: {euros(o['premium'])}. "
            f"Franquicia: {euros(o['deductible'])}. Vale hasta el {moment(o['valid_until'])}. "
            f"Situación: {OFFERS.get(o['status'], o['status'])}."
        )
        if start := o.get("effective_from"):
            text += f" Empieza el {day(start)}."
        if covers := o.get("coverages"):
            text += f" Coberturas: {', '.join(covers)}."
        if bills := o.get("billing"):
            taxes = "; ".join(f"{name}, {euros(amount)}" for name, amount in bills["taxes"])
            many = len(bills["receipts"])
            text += (
                f" Vencimiento de la póliza: {day(o['effective_to'])}. Total a pagar: {euros(bills['total'])}, en "
                f"{'un recibo' if many == 1 else f'{many} recibos'} con pago {bills['frequency']}."
                + (f" Impuestos y recargos: {taxes}." if taxes else "")
            )
        out.add(f"Oferta {n}", text)
        if quote := (o.get("answer") or {}).get("quote"):
            out.add(f"Oferta {n}: respuesta del bróker", f"El bróker contesta a la oferta {n}: «{quote}».")


def _decision(out: _Facts, case: Case, data: dict[str, Any]) -> None:
    decision, review = data.get("decision") or {}, data.get("review") or {}
    waiting = case.status in OPEN
    for reason in decision.get("reasons", []):
        if waiting:
            out.add("Motivo de la revisión", f"Lo tiene que decidir una persona. Motivo: {_end(reason)}")
        else:
            out.add("Motivo de la decisión", f"Motivo de la decisión: {_end(reason)}")
    if data.get("automatic") and decision.get("route"):
        out.add(
            "Decisión", f"Lo han decidido las reglas: {ROUTES.get(decision['route'], decision['route'])}."
        )
    if waiting:
        if review.get("blocker"):
            out.add("Qué impide aprobarlo", f"No se puede aprobar todavía: {review['blocker']}.")
        if (required := review.get("required", 1)) > 1:
            out.add("Firmas", f"Para aprobarlo hacen falta {required} firmas de personas distintas.")
    for a in review.get("approvals", []):
        out.add(
            "Firma",
            f"{a['name']} firmó el {moment(a['at'])}. Decisión: {ACTIONS.get(a['action'], a['action'])}. "
            f"{a.get('justification') or ''}".strip(),
        )
    if request := data.get("request"):
        out.add(
            "Petición al bróker",
            f"Se ha escrito al bróker el {moment(request['at'])}. Puede contestar hasta el "
            f"{moment(request['due_at'])}. Texto: {request['text'].split('Responda a este correo')[0]}",
        )


def _fields(out: _Facts, data: dict[str, Any], specs: Sequence[FieldSpec]) -> None:
    ex = data.get("extraction") or {}
    if not ex:
        return
    read, against = ex.get("fields", {}), ex.get("conflicts", {})
    for s in specs:
        e = read.get(s.name) or {}
        note = f" {e['note']}." if e.get("note") else ""
        place = None
        if e.get("page"):
            place = Place(source=e.get("source", 0), page=e["page"], quote=e.get("quote"))
        if e.get("value") is None:
            need = "Falta un dato imprescindible" if s.critical else "No consta un dato opcional"
            out.add(f"{s.label}: falta", f"{need}: {s.label}.{note}", place)
            continue
        sure = e.get("confidence", 0)
        doubt = f" Lectura dudosa, con confianza del {sure:.0%}." if sure < SURE else ""
        out.add(
            s.label,
            f"{s.label}: {_end(shown(e['value'], s.type))}{note}{doubt}",
            place,
        )
        if other := against.get(s.name):
            out.add(
                f"{s.label}: dos valores",
                f"{s.label}: otro documento dice {shown(other['value'], s.type)}. Hay que elegir cuál vale.",
                Place(source=other.get("source", 0), page=other["page"], quote=other.get("quote"))
                if other.get("page")
                else None,
            )
    if all((read.get(s.name) or {}).get("value") is not None for s in specs if s.critical):
        out.add("Datos completos", "No falta ningún dato imprescindible.")
    for flag in ex.get("injection_flags", []):
        out.add("Aviso", f"Un documento intenta dar órdenes a la IA: «{flag}».")


def _money(out: _Facts, case: Case, data: dict[str, Any]) -> None:
    if rating := data.get("rating"):
        premium = (None if "premium_delta" in data or data.get("offers") else case.premium) or rating[
            "premium"
        ]
        steps = "; ".join(f"{b['label']}, por {shown(b['factor'])}" for b in rating.get("breakdown", []))
        out.add("Prima", f"Prima anual calculada por las reglas: {euros(float(premium))}. Cálculo: {steps}.")
        if rating.get("risk_profile"):
            out.add("Perfil de riesgo", f"Perfil de riesgo: {rating['risk_profile']}.")
    elif "rating" in data:
        out.add("Prima", "La prima está sin calcular: falta un dato que la tarifa necesita.")
    if case.rules_version:
        out.add("Reglas", f"Se decide con la versión {case.rules_version} de las reglas de la Compañía.")
    if data.get("premium_delta") is not None:
        out.add(
            "Variación de prima",
            f"La prima de la póliza era {euros(data['premium_before'])} y cambia en "
            f"{euros(data['premium_delta'], signed=True)}.",
        )
    for d in data.get("diff") or []:
        name = d["field"].replace("_", " ")
        out.add("Cambio pedido", f"Cambio en {name}: de {shown(d['before'])} a {shown(d['after'])}.")
    if cover := data.get("coverage"):
        covered = {True: "Está cubierto", False: "No está cubierto"}.get(
            cover.get("covered"), "No se sabe si cubre"
        )
        amounts = {"claimed": "reclamado", "deductible": "franquicia", "payable": "a pagar"}
        told = ", ".join(f"{t} {euros(cover[k])}" for k, t in amounts.items() if cover.get(k) is not None)
        out.add(
            "Cobertura",
            f"Cobertura: {cover.get('coverage') or 'sin reconocer'}. {covered}. Importes: {told}.",
        )
    if rec := data.get("reconciliation"):
        amounts = {
            "declared": "declarado",
            "expected": "esperado",
            "received": "recibido",
            "difference": "diferencia",
        }
        told = ", ".join(f"{t} {euros(rec[k])}" for k, t in amounts.items() if rec.get(k) is not None)
        out.add("Cobro", f"Cobro: {told}. Banco: {BANK.get(rec['bank_status'], rec['bank_status'])}.")
    if pay := data.get("payout"):
        out.add(
            "Pago",
            f"Pago del siniestro {pay['claim_id']} a {pay['beneficiary']}, por "
            f"{euros(float(case.amount or 0))}, a la cuenta {pay['iban']}.",
        )


def _checks(out: _Facts, data: dict[str, Any]) -> None:
    if policy := data.get("policy"):
        state = STATUS.get(policy["status"], policy["status"])
        text = f"Póliza {policy['id']}. Estado: {state}."
        if policy.get("effective_from"):
            text += f" Vigente del {day(policy['effective_from'])} al {day(policy['effective_to'])}."
        out.add("Póliza", text)
    if fraud := data.get("fraud"):
        alerts = ". ".join(fraud.get("alerts", [])) or "Sin alertas"
        out.add(
            "Semáforo de fraude",
            f"Semáforo de fraude: {FRAUD.get(fraud['level'], fraud['level'])}. {alerts}.",
        )
    enrichment = data.get("enrichment") or {}
    for name, found in (enrichment.get("lookups") or {}).items():
        # Una Herramienta trae escrito cómo se llaman sus datos.
        source = found.get("label") or (LINE_LOOKUPS[name].label if name in LINE_LOOKUPS else name)
        labels = found.get("labels") or {k: f.label for k, f in LOOKUP_FACTS.get(name, {}).items()}
        if found.get("found") is False:
            out.add(source, f"{source}: sin respuesta útil.")
            continue
        told = [
            f"{label}: {shown(found[key])}" for key, label in labels.items() if found.get(key) is not None
        ]
        if told:
            out.add(source, f"{source}. {'. '.join(told)}.")
    research = enrichment.get("research") or {}
    for step in research.get("steps", []):
        if not (result := step.get("result")):
            continue
        source = CATALOGUE[step["tool"]].label if step["tool"] in CATALOGUE else step["tool"]
        parts = [f"{c['code']} {c['label']}" for c in result.get("codes", [])]
        parts += [result["label"]] if result.get("label") else []
        parts += [f"Peligro: {h}" for h in result.get("hazards", [])]
        parts += [result["notes"]] if result.get("notes") else []
        out.add(source, f"Consulta a {source}: {'. '.join(parts) or 'sin resultado'}.")


def _steps(out: _Facts, steps: Iterable[Mapping[str, Any]], names: Mapping[str, str]) -> None:
    for s in steps:
        if s["event"] == "QUESTION_ASKED" or not s["at"]:
            continue
        who = f" Por {names.get(s['actor'], s['actor'])}." if s["actor"] else ""
        detail = "" if s["event"] == "CASE_RECEIVED" else s["detail"][:MAX_DETAIL]
        what = LABELS.get(s["event"], s["event"])
        out.add("Historial", f"{moment(s['at'])}. {what}.{who} {detail}")


def document(number: int, name: str, pages: Sequence[str]) -> list[Source]:
    """Las páginas de un documento. `number`: 0, el que abrió el Expediente; n, el n-ésimo que se le ha unido."""
    return [
        Source(
            id=f"D{number}.{i}", title=f"{name}, página {i}", text=text, place=Place(source=number, page=i)
        )
        for i, text in enumerate(pages, 1)
        if text.strip()
    ]


def personal(case: Case, names: Iterable[str] = ()) -> list[str]:
    """Lo que hay que ocultar al modelo, además de lo que encuentre Privacidad."""
    data = case.data or {}
    read = (data.get("extraction") or {}).get("fields", {})
    review, policy = data.get("review") or {}, data.get("policy") or {}
    found = [str(read[n]["value"]) for n in PERSONAL if (read.get(n) or {}).get("value")]
    found += [case.title, policy.get("holder_name"), (data.get("payout") or {}).get("beneficiary")]
    found += [(review.get("assignee") or {}).get("name"), *(a["name"] for a in review.get("approvals", []))]
    return list(dict.fromkeys(x for x in [*found, *names] if x))

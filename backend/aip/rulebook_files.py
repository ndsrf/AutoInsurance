"""Paquete de reglas en ficheros YAML: una carpeta por Compañía, una por sección y por Ramo (ADR 014 y 016)."""

import io
import re
import zipfile
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from .rulebook import OPTIONAL, SECTIONS, Condition, Integration, Package, Tool, problems
from .rulebook_v1 import OLD

HEADER = "paquete.yaml"
MAX_FILES, MAX_BYTES = 250, 1_000_000
# Un Ramo: `ramos/ciber/ramo.yaml`, sus reglas y, si las tiene propias, las de sus siniestros.
LINE = re.compile(r"ramos/([a-z][a-z0-9]{2,19})/(.+)")
CARD = "ramo.yaml"
# Una Herramienta por fichero, con el nombre de su id (ADR 029).
TOOLS = "herramientas"
TOOL = re.compile(rf"{TOOLS}/([a-z][a-z0-9_]{{2,39}})\.yaml")

# Las Integraciones van juntas: los códigos de EIAC y la lista de traductores (ADR 030).
LINKS = "integraciones"
LINKS_FILE = f"{LINKS}.yaml"


class InvalidPackage(ValueError):
    """El paquete no se puede cargar. `problems` dice por qué, en frases."""

    def __init__(self, found: list[str]) -> None:
        super().__init__("; ".join(found))
        self.problems = found


class _Loader(yaml.SafeLoader):
    """Una clave repetida es un error, no la última que gana. `no` y `on` siguen siendo texto."""


def _unique(loader: _Loader, node: yaml.MappingNode) -> dict[Any, Any]:
    out: dict[Any, Any] = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=True)
        if key in out:
            raise yaml.constructor.ConstructorError(None, None, f"clave repetida: {key}", key_node.start_mark)
        out[key] = loader.construct_object(value_node, deep=True)
    return out


_Loader.yaml_implicit_resolvers = {
    first: [
        (tag, rx) for tag, rx in rules if tag not in ("tag:yaml.org,2002:bool", "tag:yaml.org,2002:timestamp")
    ]
    for first, rules in yaml.SafeLoader.yaml_implicit_resolvers.items()
}
_Loader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _unique)
for _first in "sSnN":
    _Loader.add_implicit_resolver("tag:aip,2026:si_no", re.compile(r"^(?:sí|no)$"), [_first])
_Loader.add_constructor("tag:aip,2026:si_no", lambda _, node: node.value != "no")


PARTS = ("condiciones.yaml", "criterios.yaml", "casos.yaml")
FILES = [HEADER, *(f"{s}/{part}" for s in SECTIONS if s not in OPTIONAL for part in PARTS)]


def _cover_files(folder: str, card: bool = True) -> dict[str, bool]:
    """Ficheros de un Ramo y si son imprescindibles. Sin `card`, los de Property y Life en el formato 1."""
    out = dict.fromkeys([*PARTS, "prima.yaml", *([CARD] if card else [])], True) | {"campos.yaml": False}
    return {f"{folder}/{f}": needed for f, needed in out.items()}


def _line_files(name: str, given: Iterable[str]) -> dict[str, bool]:
    folder = f"ramos/{name}"
    claims = [f"{folder}/siniestros/{part}" for part in PARTS]
    return _cover_files(folder) | dict.fromkeys(claims if set(claims) & set(given) else [], True)


SPANISH = {
    "missing": "falta",
    "extra_forbidden": "no se conoce",
    "float_parsing": "tiene que ser un número",
    "float_type": "tiene que ser un número",
    "finite_number": "tiene que ser un número finito",
    "int_parsing": "tiene que ser un número entero",
    "int_type": "tiene que ser un número entero",
    "string_type": "tiene que ser un texto",
    "string_too_short": "está vacío o es demasiado corto",
    "string_too_long": "es demasiado largo",
    "string_pattern_mismatch": "tiene un formato que no se admite",
    "list_type": "tiene que ser una lista",
    "too_short": "no puede estar vacío",
    "too_long": "tiene demasiados elementos",
    "literal_error": "no es uno de los valores admitidos",
    "model_type": "no tiene la forma esperada",
    "dict_type": "no tiene la forma esperada",
    "bool_type": "tiene que ser sí o no",
}


def _explain(e: ValidationError) -> list[str]:
    out = []
    for x in e.errors():
        where = " › ".join(
            str(p + 1 if isinstance(p, int) else p)  # en la pantalla se cuenta desde uno
            for p in x["loc"]
            if not str(p).startswith(("function-", "list[", "constrained"))
        )
        what = SPANISH.get(x["type"]) or x["msg"].removeprefix("Value error, ")
        out.append(f"{where}: {what}" if where else what)
    return list(dict.fromkeys(out))


def check(content: Any) -> Package:
    """El paquete validado entero: forma y significado."""
    try:
        package = Package.model_validate(content)
    except ValidationError as e:
        raise InvalidPackage(_explain(e)) from e
    if found := problems(package):
        raise InvalidPackage(found)
    return package


def load(name: str, text: str) -> Any:
    """Un YAML con lo justo: sin anclas, alias ni etiquetas."""
    if re.search(r"(?m)(^|[\s:\-\[,])[&*]\w", text):
        raise InvalidPackage([f"{name}: no se admiten anclas ni alias de YAML"])
    try:
        return yaml.load(text, Loader=_Loader)  # noqa: S506  # deriva de SafeLoader
    except (yaml.YAMLError, RecursionError) as e:
        mark = getattr(e, "problem_mark", None)
        line = f", línea {mark.line + 1}" if mark else ""
        raise InvalidPackage([f"{name}{line}: {getattr(e, 'problem', None) or 'no es YAML válido'}"]) from e


def _section(read: dict[str, Any], folder: str, priced: bool) -> dict[str, Any]:
    out = {
        "condiciones": read[f"{folder}/condiciones.yaml"] or {},
        "criterios": read[f"{folder}/criterios.yaml"] or [],
        "pruebas": read[f"{folder}/casos.yaml"] or {},
    }
    if priced:
        out |= {
            "prima": read[f"{folder}/prima.yaml"] or {},
            "campos": read.get(f"{folder}/campos.yaml") or [],
        }
    return out


def _card(raw: Any, name: str) -> dict[str, Any]:
    """El id es el nombre de la carpeta: escrito dos veces podría no coincidir."""
    card = raw if isinstance(raw, dict) else {}
    if clash := set(card) & {"id", "condiciones", "criterios", "pruebas", "prima", "campos", "siniestros"}:
        raise InvalidPackage([f"ramos/{name}/{CARD}: {', '.join(sorted(clash))} no va en este fichero"])
    return {"id": name, **card}


def _tool(raw: Any, name: str, id_: str) -> Any:
    if isinstance(raw, dict) and raw.get("id") != id_:
        raise InvalidPackage([f"{name}: el fichero se llama como el «id» que lleva dentro"])
    return raw


def read_tool(name: str, text: str) -> Tool:
    """Una Herramienta suelta, antes de añadirla a unas reglas."""
    try:
        tool = Tool.model_validate(load(name, text))
    except ValidationError as e:
        raise InvalidPackage(_explain(e)) from e
    if found := tool.problems():
        raise InvalidPackage(found)
    return tool


def read_integration(name: str, text: str) -> Integration:
    """Una Integración suelta, antes de añadirla a unas reglas."""
    try:
        found = Integration.model_validate(load(name, text))
    except ValidationError as e:
        raise InvalidPackage(_explain(e)) from e
    if wrong := found.problems():
        raise InvalidPackage(wrong)
    return found


def _links(raw: Any) -> Any:
    if isinstance(raw, dict) and (wrong := sorted(set(raw) - {"eiac", "lista"})):
        raise InvalidPackage([f"{LINKS_FILE}: no se conoce {', '.join(map(str, wrong))}"])
    return raw or {}


def parse(files: dict[str, str]) -> Package:
    if len(files) > MAX_FILES or sum(len(t.encode()) for t in files.values()) > MAX_BYTES:
        raise InvalidPackage(["El paquete es demasiado grande"])
    names = list(dict.fromkeys(m[1] for n in sorted(files) if (m := LINE.fullmatch(n))))
    needed = dict.fromkeys(FILES, True)
    given = [
        s
        for s in SECTIONS
        if s not in (TOOLS, LINKS) and (s not in OPTIONAL or any(n.startswith(f"{s}/") for n in files))
    ]
    tools = {n: m[1] for n in sorted(files) if (m := TOOL.fullmatch(n))}
    needed |= dict.fromkeys([*tools, *([LINKS_FILE] if LINKS_FILE in files else [])], True)
    needed |= {f"{s}/{part}": True for s in given for part in PARTS}
    # Lo que se exportó antes del formato 2 se puede seguir importando.
    old = [s for s in OLD if any(n.startswith(f"{s}/") for n in files)]
    for s in old:
        needed |= _cover_files(s, card=False)
    for name in names:
        needed |= _line_files(name, files)
    found: list[str] = [f"Fichero desconocido: {n}" for n in sorted(set(files) - set(needed))]
    found += [f"Falta el fichero {n}" for n, must in needed.items() if must and n not in files]
    if found:
        raise InvalidPackage(found)
    read: dict[str, Any] = {}
    for name, text in files.items():
        read[name] = load(name, text)
    header = read[HEADER] if isinstance(read[HEADER], dict) else {}
    if clash := set(header) & {*SECTIONS, *OLD, "ramos"}:
        raise InvalidPackage([f"{HEADER}: {', '.join(sorted(clash))} va en su carpeta"])
    content: dict[str, Any] = dict(header)
    for s in [*given, *old]:
        content[s] = _section(read, s, priced=s in old)
    if tools:
        content[TOOLS] = {"lista": [_tool(read[n], n, id_) for n, id_ in tools.items()]}
    if LINKS_FILE in files:
        content[LINKS] = _links(read[LINKS_FILE])
    content["ramos"] = [
        {
            **_card(read[f"ramos/{name}/{CARD}"], name),
            **_section(read, f"ramos/{name}", priced=True),
            **(
                {"siniestros": _section(read, f"ramos/{name}/siniestros", priced=False)}
                if f"ramos/{name}/siniestros/{PARTS[0]}" in read
                else {}
            ),
        }
        for name in names
    ]
    return check(content)


# --- Escritura --------------------------------------------------------------------------------------------------
class _Dumper(yaml.SafeDumper):
    def increase_indent(self, flow: bool = False, **_: bool) -> None:
        return super().increase_indent(flow, False)


# Los sí o no van sin comillas; un texto que se confunda con ellos, con comillas.
_Dumper.add_implicit_resolver("tag:yaml.org,2002:bool", re.compile(r"^(?:sí)$"), ["s"])
_Dumper.add_representer(bool, lambda d, v: d.represent_scalar("tag:yaml.org,2002:bool", "sí" if v else "no"))
_Dumper.add_representer(
    float,
    lambda d, v: d.represent_scalar(
        "tag:yaml.org,2002:int" if v == int(v) else "tag:yaml.org,2002:float",
        str(int(v)) if v == int(v) else format(v, ".10f").rstrip("0"),
    ),
)


def _text(value: Any) -> str:
    return yaml.dump(value, Dumper=_Dumper, allow_unicode=True, sort_keys=False, width=110)


def _given(d: dict[str, Any]) -> dict[str, Any]:
    """Sin lo que está vacío."""
    return {k: list(v) if isinstance(v, tuple) else v for k, v in d.items() if v}


def _field(f: dict[str, Any]) -> dict[str, Any]:
    out = _rule(f)
    if groups := out.get("agrupa"):
        out["agrupa"] = {**groups, "grupos": [_given(g) for g in groups["grupos"]]}
    return out


def _rule(r: dict[str, Any]) -> dict[str, Any]:
    out = {
        k: [str(Condition(**c)) for c in v] if k in ("si", "si_alguna", "solo_si") else v
        for k, v in r.items()
        if v
    }
    if changes := out.get("cambios"):
        out["cambios"] = {k: v for k, v in changes.items() if v is not None}
    return out


def _step(s: dict[str, Any]) -> dict[str, Any]:
    out = {k: v for k, v in s.items() if v is not None}
    if "valores" in out:
        out["valores"] = {v["es"]: v["vale"] for v in out["valores"]}
    return out


def _dump_section(section: dict[str, Any], folder: str) -> dict[str, str]:
    terms = section["condiciones"]
    if "cobertura_por_tipo" in terms:
        terms["cobertura_por_tipo"] = {m["tipo"]: m["cobertura"] for m in terms["cobertura_por_tipo"]}
    if "sublimites" in terms:
        terms["sublimites"] = {x["cobertura"]: x["hasta"] for x in terms["sublimites"]}
    if "otras_franquicias" in terms:
        terms["otras_franquicias"] = {x["importe"]: x["vale"] for x in terms["otras_franquicias"]}
    if changes := terms.get("cambios_del_broker"):
        for k in ("quitar_coberturas", "anadir_coberturas"):
            changes[k] = {x["cobertura"]: x["vale"] for x in changes[k]}
    if "tipos" in terms:
        terms["tipos"] = [{k: v for k, v in t.items() if v} for t in terms["tipos"]]
    cases = section["pruebas"]
    for c in cases["casos"]:
        c["esperado"] = {k: v for k, v in c["esperado"].items() if v is not None}
    out = {
        f"{folder}/condiciones.yaml": _text(terms),
        f"{folder}/criterios.yaml": _text([_rule(r) for r in section["criterios"]]),
        f"{folder}/casos.yaml": _text({k: v for k, v in cases.items() if v} or {"casos": []}),
    }
    if "prima" in section:
        price = section["prima"]
        price["pasos"] = [_step(x) for x in price["pasos"]]
        out[f"{folder}/prima.yaml"] = _text(price)
        out[f"{folder}/campos.yaml"] = _text([_field(f) for f in section["campos"]])
    return out


def dump(p: Package) -> dict[str, str]:
    """Los ficheros del paquete. `parse(dump(p)) == p`."""
    raw = p.model_dump()
    out = {HEADER: _text({k: raw[k] for k in ("formato", "compania", "nombre")})}
    for s in (s for s in SECTIONS if raw[s] and s not in (TOOLS, LINKS)):
        out |= _dump_section(raw[s], s)
    for t in (raw[TOOLS] or {}).get("lista", []):
        t["recibe"] = {x["nombre"]: x["tipo"] for x in t["recibe"]}
        t["devuelve"] = [_given(x) for x in t["devuelve"]]
        t["ejemplos"] = [{k: v for k, v in e.items() if v} for e in t["ejemplos"]]
        out[f"{TOOLS}/{t['id']}.yaml"] = _text(t)
    if links := raw[LINKS]:
        eiac = _given(links["eiac"] or {})
        listed = [{k: v for k, v in x.items() if v or v is False} for x in links["lista"]]
        for x in listed:
            x["ejemplos"] = [_given(e) for e in x["ejemplos"]]
        out[LINKS_FILE] = _text({k: v for k, v in (("eiac", eiac), ("lista", listed)) if v})
    for line in raw.get("ramos", []):
        folder = f"ramos/{line['id']}"
        card = {k: line[k] for k in ("nombre", "descripcion", "titulos", "palabras", "suma", "rechazo")}
        card["suma"] = _given(card["suma"])
        card["consultas"] = {u["consulta"]: u["con"] for u in line["consultas"]}
        card["investigacion"] = _given(line["investigacion"] or {})
        card["calculados"] = [_given(d) for d in line["calculados"]]
        out[f"{folder}/{CARD}"] = _text(_given(card))
        out |= _dump_section(line, folder)
        if line["siniestros"]:
            out |= _dump_section(line["siniestros"], f"{folder}/siniestros")
    return out


def read_folder(folder: Path) -> Package:
    files = {f.relative_to(folder).as_posix(): f.read_text(encoding="utf-8") for f in folder.rglob("*.yaml")}
    if not files:
        raise InvalidPackage([f"No hay ningún paquete en {folder}"])
    return parse(files)


def as_zip(p: Package, version: str) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in dump(p).items():
            z.writestr(f"{p.compania}-{version}/{name}", text)
    return buffer.getvalue()

"""Paquete de reglas en ficheros YAML: una carpeta por Compañía, una por sección (ADR 014)."""

import io
import re
import zipfile
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from .rulebook import BASES, SECTIONS, Condition, Package, problems

HEADER = "paquete.yaml"
MAX_FILES, MAX_BYTES = 40, 400_000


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


def _expected() -> list[str]:
    out = [HEADER]
    for s in SECTIONS:
        out += [f"{s}/condiciones.yaml", f"{s}/criterios.yaml", f"{s}/casos.yaml"]
        if s in BASES:
            out += [f"{s}/prima.yaml", f"{s}/campos.yaml"]
    return out


FILES = _expected()
# Quien no pide ningún dato propio puede no tenerlo.
OPTIONAL = [f"{s}/campos.yaml" for s in BASES]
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


def parse(files: dict[str, str]) -> Package:
    if len(files) > MAX_FILES or sum(len(t.encode()) for t in files.values()) > MAX_BYTES:
        raise InvalidPackage(["El paquete es demasiado grande"])
    found: list[str] = [f"Fichero desconocido: {n}" for n in sorted(set(files) - set(FILES))]
    found += [f"Falta el fichero {n}" for n in FILES if n not in files and n not in OPTIONAL]
    if found:
        raise InvalidPackage(found)
    read: dict[str, Any] = {}
    for name, text in files.items():
        read[name] = load(name, text)
    header = read[HEADER] if isinstance(read[HEADER], dict) else {}
    if clash := set(header) & set(SECTIONS):
        raise InvalidPackage([f"{HEADER}: {', '.join(sorted(clash))} va en su carpeta"])
    content: dict[str, Any] = dict(header)
    for s in SECTIONS:
        content[s] = {
            "condiciones": read[f"{s}/condiciones.yaml"] or {},
            "criterios": read[f"{s}/criterios.yaml"] or [],
            "pruebas": read[f"{s}/casos.yaml"] or {},
        }
        if s in BASES:
            content[s]["prima"] = read[f"{s}/prima.yaml"] or {}
            content[s]["campos"] = read.get(f"{s}/campos.yaml") or []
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


def _rule(r: dict[str, Any]) -> dict[str, Any]:
    return {
        k: [str(Condition(**c)) for c in v] if k in ("si", "si_alguna", "solo_si") else v
        for k, v in r.items()
        if v
    }


def _step(s: dict[str, Any]) -> dict[str, Any]:
    out = {k: v for k, v in s.items() if v is not None}
    if "valores" in out:
        out["valores"] = {v["es"]: v["vale"] for v in out["valores"]}
    return out


def dump(p: Package) -> dict[str, str]:
    """Los ficheros del paquete. `parse(dump(p)) == p`."""
    raw = p.model_dump()
    out = {HEADER: _text({k: raw[k] for k in ("formato", "compania", "nombre")})}
    for s in SECTIONS:
        section = raw[s]
        terms = section["condiciones"]
        if s == "siniestros":
            terms["cobertura_por_tipo"] = {m["tipo"]: m["cobertura"] for m in terms["cobertura_por_tipo"]}
        out[f"{s}/condiciones.yaml"] = _text(terms)
        out[f"{s}/criterios.yaml"] = _text([_rule(r) for r in section["criterios"]])
        cases = section["pruebas"]
        for c in cases["casos"]:
            c["esperado"] = {k: v for k, v in c["esperado"].items() if v is not None}
        out[f"{s}/casos.yaml"] = _text({k: v for k, v in cases.items() if v} or {"casos": []})
        if s in BASES:
            price = section["prima"]
            price["pasos"] = [_step(x) for x in price["pasos"]]
            out[f"{s}/prima.yaml"] = _text(price)
            out[f"{s}/campos.yaml"] = _text([_rule(f) for f in section["campos"]])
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

"""La documentación canónica y el código no pueden contradecirse."""

import hashlib
import json
import re
import sys
from pathlib import Path

from aip import prompts
from aip.reference import USERS
from aip.samples import SCENARIOS
from aip.security.access import PROFILES, profile_of, screens_for

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
FEATURE_MAP = (ROOT / "docs/feature-map.md").read_text(encoding="utf-8")
PERSONAS = (ROOT / "docs/personas.md").read_text(encoding="utf-8")
SPECS = ROOT / "openspec/specs"


def sections(text: str = FEATURE_MAP) -> dict[str, str]:
    parts = re.split(r"^## `([\w-]+)`.*$", text, flags=re.M)
    return dict(zip(parts[1::2], parts[2::2], strict=True))


def test_every_spec_has_its_section_in_the_feature_map():
    folders = {p.name for p in SPECS.iterdir()}
    assert folders == set(sections()), "openspec/specs y docs/feature-map.md van 1:1"


def test_feature_map_lists_the_real_scenarios():
    rows = re.findall(r"^\| `(\w+)` \| (.+?) \| `(\w+)` \|$", FEATURE_MAP, flags=re.M)
    assert sorted(rows) == sorted((s.id, s.label, s.expected) for s in SCENARIOS.values())


def test_feature_map_points_to_real_code():
    for name, body in sections().items():
        for path in re.findall(r"`((?:backend|frontend|scripts)/[^`]+)`", body):
            assert (ROOT / path).exists(), f"{name}: no existe {path}"
        for route in re.findall(r"\*\*Pantalla:\*\* `(/\w+)`", body):
            assert (ROOT / f"frontend/app{route}/page.tsx").exists(), f"{name}: no existe la pantalla {route}"
        for workflow in re.findall(r"`(\w+Workflow)`", body):
            source = "".join(p.read_text() for p in (ROOT / "backend/aip/workflows").glob("*.py"))
            assert f"class {workflow}(" in source, f"{name}: no existe {workflow}"


def test_every_scenario_in_a_spec_names_a_real_test():
    for spec in SPECS.glob("*/spec.md"):
        for block in re.split(r"^#### Scenario: ", spec.read_text(encoding="utf-8"), flags=re.M)[1:]:
            title = f"{spec.parent.name}: {block.splitlines()[0]}"
            proofs = re.findall(r"^Prueba: `([^`]+)`", block, flags=re.M)
            assert proofs, f"{title}: falta la línea «Prueba:»"
            for proof in proofs:
                path, _, function = proof.partition("::")
                assert (ROOT / path).exists(), f"{title}: no existe {path}"
                assert not function or f"def {function}(" in (ROOT / path).read_text(), f"{title}: {proof}"


def test_personas_and_specs_link_to_each_other():
    personas = sections(PERSONAS)
    from_specs, from_personas = set(), set()
    for spec in SPECS.glob("*/spec.md"):
        name = spec.parent.name
        text = spec.read_text(encoding="utf-8")
        line = re.search(r"^\*\*Personas:\*\* (.+)$", text.split("## Purpose")[0], flags=re.M)
        assert line, f"{name}: falta la línea «Personas» antes de Purpose, con enlaces a docs/personas.md"
        linked = re.findall(r"\]\(\.\./\.\./\.\./docs/personas\.md#([\w-]+)\)", line[1])
        assert linked, f"{name}: la línea «Personas» no enlaza con docs/personas.md"
        for persona in re.findall(r"personas\.md#([\w-]+)", text):
            assert persona in personas, f"{name}: la persona «{persona}» no está en docs/personas.md"
        from_specs |= {(persona, name) for persona in linked}
    for persona, body in personas.items():
        linked = re.findall(r"\]\(\.\./openspec/specs/([\w-]+)/spec\.md\)", body)
        assert linked, f"docs/personas.md: «{persona}» no enlaza con ninguna especificación"
        for name in linked:
            assert (SPECS / name / "spec.md").exists(), (
                f"docs/personas.md: no existe la especificación {name}"
            )
        from_personas |= {(persona, name) for name in linked}
    for persona, name in sorted(from_specs - from_personas):
        raise AssertionError(f"docs/personas.md: a «{persona}» le falta el enlace a {name}")
    for persona, name in sorted(from_personas - from_specs):
        raise AssertionError(f"{name}: a su línea «Personas» le falta «{persona}»")


def test_personas_match_the_profiles():
    personas = sections(PERSONAS)
    for persona in personas:
        assert f"](#{persona})" in PERSONAS, f"docs/personas.md: «{persona}» falta en la tabla del principio"
    for profile, roles in PROFILES.items():
        assert profile in personas, f"docs/personas.md: falta el Perfil «{profile}»"
        users = {username for username, _, _, given in USERS if profile_of(given) == profile}
        for label, real in [("Usuarios de la demo", users), ("Pantallas", set(screens_for(roles)))]:
            line = re.search(rf"^- \*\*{label}:\*\* (.+)$", personas[profile], flags=re.M)
            told = set(re.findall(r"`([^`]+)`", line[1])) if line else set()
            assert told == real, f"docs/personas.md: «{label}» de «{profile}» debe ser {sorted(real)}"


def test_docs_use_the_glossary():
    glossary = (ROOT / "docs/glossary.md").read_text(encoding="utf-8")
    banned = re.findall(
        r"^\| `([^`]+)` \| (.+?) \|$", glossary.split("## Sinónimos prohibidos")[1], flags=re.M
    )
    assert banned
    files = [*SPECS.glob("*/spec.md"), *(ROOT / "docs").rglob("*.md"), ROOT / "README.md", ROOT / "AGENTS.md"]
    for path in files:
        if path.name == "glossary.md":
            continue
        text = path.read_text(encoding="utf-8")
        for word, use in banned:
            hit = re.search(rf"\b{re.escape(word)}s?\b", text, flags=re.I)
            assert not hit, f"{path.relative_to(ROOT)}: «{word}» está prohibido, usa «{use}»"


def test_documented_commands_exist():
    from cli import parser

    commands = set(parser()._subparsers._group_actions[0].choices)
    targets = set(re.findall(r"^([\w-]+):", (ROOT / "Makefile").read_text(), flags=re.M))
    documents = [
        "README.md",
        "AGENTS.md",
        "docs/manual.md",
        "docs/personas.md",
        ".github/pull_request_template.md",
    ]
    for path in (ROOT / name for name in documents):
        text = path.read_text(encoding="utf-8")
        for used in re.findall(r"\./seguros (\w[\w-]*)", text):
            assert used in commands, f"{path.name}: ./seguros {used} no existe"
        for used in re.findall(r"`make (\w[\w-]*)", text):
            assert used in targets, f"{path.name}: make {used} no existe"


def test_prompt_changes_bump_the_version():
    lock = prompts.read_lock()
    assert not (problems := prompts.unversioned_changes(lock)), "\n".join(problems)
    assert prompts.updated_lock(lock) == lock, (
        "Ejecuta `python -m aip.prompts` para registrar la versión nueva"
    )


def skill_hash(folder: Path) -> str:
    """Misma huella que calcula la herramienta `skills` al escribir skills-lock.json."""
    digest = hashlib.sha256()
    files = {p.relative_to(folder).as_posix(): p for p in folder.rglob("*") if p.is_file()}
    for name in sorted(files, key=str.encode):
        content = files[name].read_bytes().replace(b"\r\n", b"\n")
        digest.update(name.encode() + b"\0" + str(len(content)).encode() + b"\0" + content)
    return digest.hexdigest()


def test_vendored_skills_are_untouched():
    lock = json.loads((ROOT / "skills-lock.json").read_text())["skills"]
    folder = ROOT / ".agents/skills"
    assert {p.name for p in folder.iterdir()} == set(lock)
    for name, entry in lock.items():
        assert skill_hash(folder / name) == entry["computedHash"], (
            f"La skill {name} no coincide con su huella"
        )

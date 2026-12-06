import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / "src" / "urbanium" / "core"
CITY_IDS = tuple(
    path.name
    for path in (Path(__file__).resolve().parents[1] / "cities").iterdir()
    if path.is_dir()
)


def test_core_does_not_import_city_specific_packages() -> None:
    forbidden_prefixes = ("urbanium.cities", "cities.berlin", "cities.mainz")
    violations: list[str] = []

    for path in CORE.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.startswith(forbidden_prefixes):
                        violations.append(f"{path}: import {alias.name}")
            elif isinstance(node, ast.ImportFrom) and node.module:
                if node.module.startswith(forbidden_prefixes):
                    violations.append(f"{path}: from {node.module}")

    assert not violations, "city-specific imports leaked into core: " + "; ".join(violations)


def test_core_does_not_depend_on_rdf_projection_libraries() -> None:
    forbidden_prefixes = ("rdflib", "pyshacl", "urbanium.semantics")
    violations: list[str] = []

    for path in CORE.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.startswith(forbidden_prefixes):
                        violations.append(f"{path}: import {alias.name}")
            elif isinstance(node, ast.ImportFrom) and node.module:
                if node.module.startswith(forbidden_prefixes):
                    violations.append(f"{path}: from {node.module}")

    assert not violations, "semantic projection imports leaked into core: " + "; ".join(violations)


def test_core_does_not_depend_on_the_api_framework() -> None:
    forbidden_prefixes = ("fastapi", "uvicorn", "urbanium.api")
    violations: list[str] = []

    for path in CORE.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.startswith(forbidden_prefixes):
                        violations.append(f"{path}: import {alias.name}")
            elif isinstance(node, ast.ImportFrom) and node.module:
                if node.module.startswith(forbidden_prefixes):
                    violations.append(f"{path}: from {node.module}")

    assert not violations, "API framework imports leaked into core: " + "; ".join(violations)


def test_agents_depend_on_capabilities_not_on_providers_or_applications() -> None:
    agents = ROOT / "src" / "urbanium" / "agents"
    forbidden_prefixes = (
        "urbanium.providers",
        "urbanium.api",
        "urbanium.twin",
        "fastapi",
        "cities",
    )
    violations: list[str] = []

    for path in agents.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.startswith(forbidden_prefixes):
                        violations.append(f"{path}: import {alias.name}")
            elif isinstance(node, ast.ImportFrom) and node.module:
                if node.module.startswith(forbidden_prefixes):
                    violations.append(f"{path}: from {node.module}")
        text = path.read_text(encoding="utf-8").casefold()
        for city in CITY_IDS:
            if city in text:
                violations.append(f"{path}: names city '{city}'")

    assert not violations, "agent boundary violated: " + "; ".join(violations)


def test_core_does_not_depend_on_the_twin_application_layer() -> None:
    violations: list[str] = []
    for path in CORE.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                if node.module.startswith(("urbanium.twin", "urbanium.agents")):
                    violations.append(f"{path}: from {node.module}")
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.startswith(("urbanium.twin", "urbanium.agents")):
                        violations.append(f"{path}: import {alias.name}")
    assert not violations, "twin/agent imports leaked into core: " + "; ".join(violations)

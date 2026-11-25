# hotdocs-criterion: sha256:d58c75fdcbe032287bbd2c9b23f03b706002eb8a087a3c7bd8f9c28df92e2c31
"""AC-INIT-005: the scaffolded models/example.yml matches Scaffold.md byte
for byte, and the scaffolded project compiles cleanly with compile-task."""

import importlib.util
import json
import os
import sys
from pathlib import Path

import dmt_init


EXPECTED_EXAMPLE_LINES = [
    "version: 1",
    "entities:",
    "  - name: customer",
    "    description: A customer who places orders.",
    "    columns:",
    "      - name: id",
    "        type: bigint",
    "        primary_key: true",
    "      - name: email",
    "        type: string(320)",
    "        nullable: false",
    "        unique: true",
    "      - name: created_at",
    "        type: timestamp_tz",
    "        default: current_timestamp",
    "  - name: orders",
    "    description: An order placed by a customer.",
    "    columns:",
    "      - name: id",
    "        type: bigint",
    "        primary_key: true",
    "      - name: customer_id",
    "        type: bigint",
    "        nullable: false",
    "        references: \"ref('customer')\"",
    "      - name: amount",
    "        type: decimal(12,2)",
    "    checks:",
    "      - expression: \"amount >= 0\"",
]
EXPECTED_EXAMPLE = "\n".join(EXPECTED_EXAMPLE_LINES) + "\n"


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _has(value, name):
    if isinstance(value, dict):
        return name in value
    return hasattr(value, name)


def _load_compile_task():
    gen = next(p for p in Path(dmt_init.__file__).resolve().parents if p.name == "gen")
    base = gen / "compile-task"
    flat = base / "compile_task.py"
    path = flat if flat.is_file() else base / "compile_task" / "__init__.py"
    module_name = "compile_task"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _entity_checks(node):
    """Collect entity-level check expressions from a manifest node dict."""
    if isinstance(node, dict) and isinstance(node.get("checks"), list):
        out = []
        for c in node["checks"]:
            if isinstance(c, dict):
                out.append(c.get("expression"))
            else:
                out.append(c)
        return out
    out = []
    constraints = node.get("constraints") if isinstance(node, dict) else None
    if isinstance(constraints, list):
        for c in constraints:
            if isinstance(c, dict):
                kind = c.get("type", c.get("kind"))
                if kind == "check" or (kind is None and "expression" in c):
                    out.append(c.get("expression"))
    elif isinstance(constraints, dict):
        checks = constraints.get("checks", constraints.get("check"))
        if isinstance(checks, list):
            for c in checks:
                out.append(c.get("expression") if isinstance(c, dict) else c)
    return out


def test_ac_init_005_scaffold_example_and_compiles(tmp_path, capsys, monkeypatch):
    project = tmp_path / "shop"
    monkeypatch.chdir(tmp_path)

    created = dmt_init.scaffold("shop", str(project))
    assert project.is_dir()
    created_norm = [str(p).replace("\\", "/") for p in created]
    assert "models/example.yml" in created_norm

    example = project / "models" / "example.yml"
    with open(example, "rb") as fh:
        raw = fh.read()
    assert raw == EXPECTED_EXAMPLE.encode("utf-8")

    compile_task = _load_compile_task()
    capsys.readouterr()
    rc = compile_task.main(
        ["compile", "--project-dir", str(project), "--profiles-dir", str(project)]
    )
    captured = capsys.readouterr()
    assert rc == 0, captured.err
    assert "error" not in captured.err

    manifest_path = project / "target" / "manifest.json"
    assert manifest_path.is_file()
    with open(manifest_path, "r", encoding="utf-8") as fh:
        manifest = json.load(fh)

    nodes = manifest["nodes"]
    assert "entity.shop.customer" in nodes
    assert "entity.shop.orders" in nodes

    orders = nodes["entity.shop.orders"]
    checks = _entity_checks(orders)
    assert checks == ["amount >= 0"], orders
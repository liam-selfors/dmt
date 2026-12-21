# hotdocs-criterion: sha256:b9ee4b84c7823b81ee36a0b504a6106c2551930f90d4eceb7e7c02a03dc0ce0a
"""AC-INIT-005: the scaffolded example model is byte-exact and compiles cleanly.

Covers: R-INIT-002
"""
import importlib.util
import json
import sys
from pathlib import Path

import dmt_init


EXPECTED_EXAMPLE_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    description: A customer who places orders.\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: email\n"
    "        type: string(320)\n"
    "        nullable: false\n"
    "        unique: true\n"
    "      - name: created_at\n"
    "        type: timestamp_tz\n"
    "        default: current_timestamp\n"
    "  - name: orders\n"
    "    description: An order placed by a customer.\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        nullable: false\n"
    "        references: \"ref('customer')\"\n"
    "      - name: amount\n"
    "        type: decimal(12,2)\n"
    "    checks:\n"
    "      - expression: \"amount >= 0\"\n"
)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _load_compile_task():
    gen = next(p for p in Path(dmt_init.__file__).resolve().parents if p.name == "gen")
    base = gen / "compile-task"
    flat = base / "compile_task.py"
    path = flat if flat.is_file() else base / "compile_task" / "__init__.py"
    existing = sys.modules.get("compile_task")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "compile_task")


def _collect_check_expressions(node):
    """Gather the expressions of every check constraint on a manifest node."""
    expressions = []
    if isinstance(node, dict):
        checks = node.get("checks")
        if isinstance(checks, list):
            for check in checks:
                if isinstance(check, dict) and "expression" in check:
                    expressions.append(check["expression"])
                elif isinstance(check, str):
                    expressions.append(check)
        constraints = node.get("constraints")
        if isinstance(constraints, list):
            for c in constraints:
                if not isinstance(c, dict):
                    continue
                kind = c.get("kind", c.get("type", c.get("constraint_type")))
                if kind == "check" and "expression" in c:
                    expressions.append(c["expression"])
        elif isinstance(constraints, dict):
            sub = constraints.get("checks", constraints.get("check"))
            if isinstance(sub, list):
                for check in sub:
                    if isinstance(check, dict) and "expression" in check:
                        expressions.append(check["expression"])
    return expressions


def test_ac_init_005_scaffolded_project_compiles(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)

    project = tmp_path / "shop"
    dmt_init.scaffold("shop", str(project))

    # Then: the file text equals the documented block byte for byte.
    example = project / "models" / "example.yml"
    assert example.is_file()
    assert example.read_bytes() == EXPECTED_EXAMPLE_YML.encode("utf-8")

    compile_task = _load_compile_task()

    monkeypatch.chdir(project)
    capsys.readouterr()
    rc = compile_task.main(
        ["compile", "--project-dir", str(project), "--profiles-dir", str(project)]
    )
    captured = capsys.readouterr()

    assert rc == 0, captured.out + captured.err
    assert "error" not in captured.err, captured.err

    manifest_path = project / "target" / "manifest.json"
    assert manifest_path.is_file()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    nodes = manifest["nodes"]

    assert "entity.shop.customer" in nodes
    assert "entity.shop.orders" in nodes

    orders = nodes["entity.shop.orders"]
    expressions = _collect_check_expressions(orders)
    assert expressions == ["amount >= 0"], expressions
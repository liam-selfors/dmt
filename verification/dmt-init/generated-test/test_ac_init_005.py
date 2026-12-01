# hotdocs-criterion: sha256:34ed692c8194c29fb419f92ab968c04ff0321d8818a2c926071fce221c215f01
import importlib.util
import json
import os
import sys
from pathlib import Path

import dmt_init


EXPECTED_EXAMPLE = (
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


def _gen_dir():
    return next(
        p for p in Path(dmt_init.__file__).resolve().parents if p.name == "gen"
    )


def _load_compile_task():
    base = _gen_dir() / "compile-task"
    flat = base / "compile_task.py"
    path = flat if flat.is_file() else base / "compile_task" / "__init__.py"
    existing = sys.modules.get("compile_task")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "compile_task")


def _entity_checks(node):
    if not isinstance(node, dict):
        return []
    checks = node.get("checks")
    if isinstance(checks, list):
        return checks
    constraints = node.get("constraints")
    if isinstance(constraints, dict):
        inner = constraints.get("checks")
        if isinstance(inner, list):
            return inner
    if isinstance(constraints, list):
        found = []
        for c in constraints:
            if isinstance(c, dict) and str(
                c.get("type", c.get("kind", ""))
            ).lower() == "check":
                found.append(c)
        return found
    return []


def _expression(check):
    if isinstance(check, dict):
        return check.get("expression")
    if isinstance(check, str):
        return check
    return getattr(check, "expression", None)


def test_ac_init_005_scaffold_example_text_and_clean_compile(
    tmp_path, capsys, monkeypatch
):
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.chdir(tmp_path)

    project = tmp_path / "shop"
    dmt_init.scaffold("shop", str(project))

    example = project / "models" / "example.yml"
    assert example.is_file()
    assert example.read_bytes() == EXPECTED_EXAMPLE.encode("utf-8")

    compile_task = _load_compile_task()
    repo_root = str(_gen_dir().parent)

    capsys.readouterr()
    rc = compile_task.main(
        [
            "compile",
            "--project-dir",
            str(project),
            "--profiles-dir",
            str(project),
        ],
        repo_root=repo_root,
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

    orders_checks = _entity_checks(nodes["entity.shop.orders"])
    assert len(orders_checks) == 1, orders_checks
    assert _expression(orders_checks[0]) == "amount >= 0"
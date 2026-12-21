# hotdocs-criterion: sha256:3cd17ae5f96c625f6cb34ddc5d48b03c8ba934a39084b684efc094619864bf7a
import importlib.util
import os
import sys
from pathlib import Path

import model_compiler


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _dependency(slug):
    module_name = slug.replace("-", "_")
    gen = next(p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen")
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _build_project(project_dir):
    _write(
        project_dir / "dmt_project.yml",
        "name: shop\n"
        + "config-version: 1\n"
        + "models:\n"
        + "  shop:\n"
        + "    finance:\n"
        + "      +schema: fin\n"
        + "      +tags: [finance]\n"
        + "      +enforcement: test\n",
    )
    _write(
        project_dir / "models" / "core.yml",
        "version: 1\n"
        + "entities:\n"
        + "  - name: account\n"
        + "    columns:\n"
        + "      - name: account_id\n"
        + "        type: bigint\n"
        + "    primary_key: [account_id]\n"
        + "  - name: legacy\n"
        + "    enabled: false\n"
        + "    columns:\n"
        + "      - name: legacy_id\n"
        + "        type: bigint\n"
        + "    primary_key: [legacy_id]\n",
    )
    _write(
        project_dir / "models" / "finance" / "ledger.yml",
        "version: 1\n"
        + "entities:\n"
        + "  - name: ledger\n"
        + "    tags: [gl]\n"
        + "    columns:\n"
        + "      - name: ledger_id\n"
        + "        type: bigint\n"
        + "      - name: account_id\n"
        + "        type: bigint\n"
        + "        nullable: false\n"
        + "    primary_key: [ledger_id]\n"
        + "    foreign_keys:\n"
        + "      - columns: [account_id]\n"
        + "        references: ref('account')\n",
    )


def _nodes(manifest):
    nodes = field(manifest, "nodes")
    if isinstance(nodes, dict):
        return nodes
    return {field(n, "unique_id"): n for n in nodes}


def test_ac_comp_003_folder_config_defaults(tmp_path):
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    _build_project(project_dir)

    project_config = _dependency("project-config")
    project = project_config.load_project(str(project_dir))
    target = project_config.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )

    result = model_compiler.compile_project(project, target)

    diagnostics = field(result, "diagnostics")
    assert field(result, "ok") is True, [str(d) for d in diagnostics]
    manifest = field(result, "manifest")
    assert manifest is not None

    nodes = _nodes(manifest)

    # finance entity
    assert "entity.shop.ledger" in nodes
    ledger = nodes["entity.shop.ledger"]
    assert field(ledger, "schema") == "fin"
    assert list(field(ledger, "tags")) == ["finance", "gl"]
    fks = list(field(ledger, "foreign_keys"))
    assert len(fks) == 1
    fk = fks[0]
    assert field(fk, "ref_unique_id") == "entity.shop.account"
    assert field(fk, "enforcement") == "test"

    # top entity
    assert "entity.shop.account" in nodes
    account = nodes["entity.shop.account"]
    assert field(account, "schema") == "main"

    # disabled entity absent
    assert "entity.shop.legacy" not in nodes
    for uid, node in nodes.items():
        assert field(node, "name") != "legacy", uid
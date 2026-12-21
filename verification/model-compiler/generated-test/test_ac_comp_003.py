# hotdocs-criterion: sha256:3a9274c050784e914445c8f9438f9c0e70496c9353f168d066e103f07957b604
import importlib.util
import os
import sys
from pathlib import Path

import model_compiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _tool_gen_dir():
    return next(p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen")


def _load_project_config():
    base = _tool_gen_dir() / "project-config"
    flat = base / "project_config.py"
    path = flat if flat.is_file() else base / "project_config" / "__init__.py"
    existing = sys.modules.get("project_config")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "project_config")


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_ac_comp_003_folder_config_defaults(tmp_path):
    proj = tmp_path / "shop"
    proj.mkdir()

    _write(
        proj / "dmt_project.yml",
        "name: shop\n"
        "config-version: 1\n"
        "models:\n"
        "  shop:\n"
        "    finance:\n"
        "      +schema: fin\n"
        "      +tags: [\"finance\"]\n"
        "      +enforcement: test\n",
    )

    _write(
        proj / "profiles.yml",
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      schema: main\n"
        "      path: dev.duckdb\n",
    )

    _write(
        proj / "models" / "account.yml",
        "version: 1\n"
        "entities:\n"
        "  - name: account\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "    primary_key: [id]\n"
        "  - name: legacy\n"
        "    enabled: false\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "    primary_key: [id]\n",
    )

    _write(
        proj / "models" / "finance" / "ledger.yml",
        "version: 1\n"
        "entities:\n"
        "  - name: ledger\n"
        "    tags: [\"gl\"]\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "      - name: account_id\n"
        "        type: bigint\n"
        "    primary_key: [id]\n"
        "    foreign_keys:\n"
        "      - columns: [account_id]\n"
        "        references: ref('account')\n",
    )

    project_config = _load_project_config()
    project = project_config.load_project(str(proj))
    target = project_config.load_target(project, profiles_dir=str(proj))
    assert field(target, "schema") == "main"

    result = model_compiler.compile_project(project, target)

    diagnostics = field(result, "diagnostics")
    assert result.ok, [str(d) for d in diagnostics]
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")

    assert "entity.shop.ledger" in nodes
    ledger = nodes["entity.shop.ledger"]
    assert field(ledger, "schema") == "fin"
    assert list(field(ledger, "tags")) == ["finance", "gl"]
    fks = field(ledger, "foreign_keys")
    assert len(fks) == 1
    assert field(fks[0], "enforcement") == "test"

    assert "entity.shop.account" in nodes
    account = nodes["entity.shop.account"]
    assert field(account, "schema") == "main"

    assert "entity.shop.legacy" not in nodes
    for uid in nodes:
        assert field(nodes[uid], "name") != "legacy"
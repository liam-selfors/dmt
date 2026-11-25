# hotdocs-criterion: sha256:27459294c0a1f9d934efdf5ee857b88a7cfac0a6497a05d68df72457ca7d9a66
import importlib.util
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


def _load_project_config():
    gen = next(p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen")
    base = gen / "project-config"
    flat = base / "project_config.py"
    path = flat if flat.is_file() else base / "project_config" / "__init__.py"
    existing = sys.modules.get("project_config")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "project_config")


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_ac_comp_003_folder_config_defaults_and_disabled(tmp_path, monkeypatch):
    monkeypatch.delenv("VAR-DMT-TARGET", raising=False)
    monkeypatch.delenv("VAR-DMT-PROFILES-DIR", raising=False)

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
        proj / "models" / "accounts.yml",
        "version: 1\n"
        "entities:\n"
        "  - name: accounts\n"
        "    columns:\n"
        "      - name: account_id\n"
        "        type: bigint\n"
        "    primary_key: [account_id]\n",
    )
    _write(
        proj / "models" / "legacy.yml",
        "version: 1\n"
        "entities:\n"
        "  - name: legacy\n"
        "    enabled: false\n"
        "    columns:\n"
        "      - name: legacy_id\n"
        "        type: bigint\n",
    )
    _write(
        proj / "models" / "finance" / "ledger.yml",
        "version: 1\n"
        "entities:\n"
        "  - name: ledger\n"
        "    tags: [\"gl\"]\n"
        "    columns:\n"
        "      - name: ledger_id\n"
        "        type: bigint\n"
        "      - name: account_id\n"
        "        type: bigint\n"
        "        nullable: false\n"
        "    primary_key: [ledger_id]\n"
        "    foreign_keys:\n"
        "      - columns: [account_id]\n"
        "        references: ref('accounts')\n",
    )

    pc = _load_project_config()
    project = pc.load_project(str(proj))
    target = pc.load_target(project, profiles_dir=str(proj), target="dev")
    assert field(target, "schema") == "main"

    result = model_compiler.compile_project(project, target)
    diags = field(result, "diagnostics")
    assert result.ok, [str(d) for d in diags]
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

    assert "entity.shop.accounts" in nodes
    accounts = nodes["entity.shop.accounts"]
    assert field(accounts, "schema") == "main"

    assert "entity.shop.legacy" not in nodes
    assert all(field(n, "name") != "legacy" for n in nodes.values())
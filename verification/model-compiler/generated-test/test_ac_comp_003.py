# hotdocs-criterion: sha256:5d8ec6ac3873ea144ee9e8a7d474cd2b389ba1ae42ee67a86027801b4d73c10c
"""AC-COMP-003: folder config from dmt_project.yml `models` supplies defaults
for schema, tags and constraint enforcement; the target schema is the fallback;
entities with enabled false are left out of the manifest."""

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
    gen = next(
        p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "project-config"
    flat = base / "project_config.py"
    path = flat if flat.is_file() else base / "project_config" / "__init__.py"
    existing = sys.modules.get("project_config")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "project_config")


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
        project_dir / "profiles.yml",
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      schema: main\n"
        + "      path: dev.duckdb\n",
    )
    _write(
        project_dir / "models" / "account.yml",
        "version: 1\n"
        + "entities:\n"
        + "  - name: account\n"
        + "    columns:\n"
        + "      - name: account_id\n"
        + "        type: bigint\n"
        + "      - name: label\n"
        + "        type: string\n"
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
        + "        references: \"ref('account')\"\n",
    )


def test_ac_comp_003_folder_config_defaults_and_disabled(tmp_path):
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    _build_project(project_dir)

    project_config = _load_project_config()
    project = project_config.load_project(str(project_dir))
    target = project_config.load_target(
        project, profiles_dir=str(project_dir), target="dev"
    )

    result = model_compiler.compile_project(project, target)

    diagnostics = field(result, "diagnostics")
    assert field(result, "ok"), "compile failed: " + repr(
        [str(d) for d in diagnostics]
    )
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")

    # Finance entity: folder schema, folder tags first then entity tags,
    # folder enforcement on its foreign key.
    assert "entity.shop.ledger" in nodes
    ledger = nodes["entity.shop.ledger"]
    assert field(ledger, "schema") == "fin"
    assert list(field(ledger, "tags")) == ["finance", "gl"]
    fks = field(ledger, "foreign_keys")
    assert len(fks) == 1
    assert field(fks[0], "enforcement") == "test"

    # Top-level entity with no schema takes the target schema.
    assert "entity.shop.account" in nodes
    account = nodes["entity.shop.account"]
    assert field(account, "schema") == "main"

    # Disabled entity is absent.
    assert "entity.shop.legacy" not in nodes
    names = [field(n, "name") for n in nodes.values()]
    assert "legacy" not in names
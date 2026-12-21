# hotdocs-criterion: sha256:3cd17ae5f96c625f6cb34ddc5d48b03c8ba934a39084b684efc094619864bf7a
"""AC-COMP-003: folder config defaults, schema fallback and disabled entities.

Covers: R-COMP-003
"""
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


def _load_project_config():
    gen = next(
        p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "project-config"
    flat = base / "project_config.py"
    path = flat if flat.is_file() else base / "project_config" / "__init__.py"
    existing = sys.modules.get("project_config")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "project_config")


def _write(path, lines):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _build_project(project_dir):
    _write(
        project_dir / "dmt_project.yml",
        [
            "name: shop",
            "config-version: 1",
            "models:",
            "  shop:",
            "    finance:",
            '      "+schema": fin',
            '      "+tags": [finance]',
            '      "+enforcement": test',
        ],
    )
    _write(
        project_dir / "models" / "finance" / "ledger.yml",
        [
            "version: 1",
            "entities:",
            "  - name: ledger",
            "    tags: [gl]",
            "    columns:",
            "      - name: ledger_id",
            "        type: bigint",
            "      - name: account_id",
            "        type: bigint",
            "        nullable: false",
            "    primary_key: [ledger_id]",
            "    foreign_keys:",
            "      - columns: [account_id]",
            "        references: \"ref('account')\"",
        ],
    )
    _write(
        project_dir / "models" / "account.yml",
        [
            "version: 1",
            "entities:",
            "  - name: account",
            "    columns:",
            "      - name: account_id",
            "        type: bigint",
            "    primary_key: [account_id]",
        ],
    )
    _write(
        project_dir / "models" / "retired.yml",
        [
            "version: 1",
            "entities:",
            "  - name: retired",
            "    enabled: false",
            "    columns:",
            "      - name: retired_id",
            "        type: bigint",
            "    primary_key: [retired_id]",
        ],
    )


def _make_target(project_config, project, project_dir):
    target_cls = getattr(project_config, "TargetConfig", None)
    if target_cls is not None:
        return target_cls(
            profile_name="shop",
            target_name="dev",
            type="duckdb",
            schema="main",
            database=None,
            threads=4,
            credentials={"path": "dev.duckdb"},
        )
    _write(
        project_dir / "profiles.yml",
        [
            "shop:",
            "  target: dev",
            "  outputs:",
            "    dev:",
            "      type: duckdb",
            "      schema: main",
            "      path: dev.duckdb",
        ],
    )
    return project_config.load_target(
        project, profiles_dir=str(project_dir), target="dev"
    )


def test_ac_comp_003_folder_config_schema_fallback_and_disabled(tmp_path):
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    _build_project(project_dir)

    project_config = _load_project_config()
    project = project_config.load_project(str(project_dir))
    target = _make_target(project_config, project, project_dir)
    assert field(target, "schema") == "main"

    result = model_compiler.compile_project(project, target)

    diagnostics = [str(d) for d in field(result, "diagnostics")]
    errors = [
        str(d) for d in field(result, "diagnostics") if field(d, "severity") == "error"
    ]
    assert errors == [], diagnostics
    manifest = field(result, "manifest")
    assert manifest is not None, diagnostics

    nodes = field(manifest, "nodes")
    assert "entity.shop.ledger" in nodes, sorted(nodes)
    assert "entity.shop.account" in nodes, sorted(nodes)

    # Finance entity: folder schema, folder tags first then its own, and the
    # folder enforcement applied to the foreign key that left it unset.
    ledger = nodes["entity.shop.ledger"]
    assert field(ledger, "schema") == "fin"
    assert list(field(ledger, "tags")) == ["finance", "gl"]
    foreign_keys = list(field(ledger, "foreign_keys"))
    assert len(foreign_keys) == 1
    assert field(foreign_keys[0], "enforcement") == "test"
    assert field(foreign_keys[0], "ref_unique_id") == "entity.shop.account"

    # Top entity: no entity, folder or project default schema -> target schema.
    account = nodes["entity.shop.account"]
    assert field(account, "schema") == "main"

    # Disabled entity is left out of the manifest.
    assert "entity.shop.retired" not in nodes
    assert all(field(node, "name") != "retired" for node in nodes.values())
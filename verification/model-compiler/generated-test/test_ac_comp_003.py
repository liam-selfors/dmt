import model_compiler

import importlib.util
import os
import sys
from pathlib import Path

import pytest


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_root():
    here = Path(model_compiler.__file__).resolve()
    for parent in here.parents:
        if parent.name == "gen":
            return parent.parent
    raise RuntimeError("could not locate tool root above model_compiler")


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _tool_root() / "gen" / slug
    flat = base / (module_name + ".py")
    pkg = base / module_name / "__init__.py"
    unique = "_ac_comp_003_" + module_name
    if flat.is_file():
        spec = importlib.util.spec_from_file_location(unique, str(flat))
    elif pkg.is_file():
        spec = importlib.util.spec_from_file_location(
            unique, str(pkg), submodule_search_locations=[str(pkg.parent)]
        )
    else:
        raise RuntimeError("dependency %s not found under %s" % (slug, base))
    module = importlib.util.module_from_spec(spec)
    sys.modules[unique] = module
    spec.loader.exec_module(module)
    return module


PROJECT_YML = """name: shop
config-version: 1
models:
  shop:
    finance:
      "+schema": fin
      "+tags": ["finance"]
      "+enforcement": test
"""

PROFILES_YML = """shop:
  target: dev
  outputs:
    dev:
      type: duckdb
      schema: main
      threads: 4
      path: dev.duckdb
"""

TOP_YML = """version: 1
entities:
  - name: customer
    columns:
      - name: customer_id
        type: bigint
        primary_key: true
      - name: full_name
        type: string
  - name: legacy
    enabled: false
    columns:
      - name: legacy_id
        type: bigint
        primary_key: true
"""

FINANCE_YML = """version: 1
entities:
  - name: ledger
    tags: ["gl"]
    columns:
      - name: ledger_id
        type: bigint
        primary_key: true
      - name: customer_id
        type: bigint
        nullable: false
    foreign_keys:
      - columns: [customer_id]
        references: ref('customer')
"""


def test_folder_config_defaults_and_disabled_entity(tmp_path):
    project_dir = tmp_path / "shop"
    (project_dir / "models" / "finance").mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text(PROJECT_YML)
    (project_dir / "profiles.yml").write_text(PROFILES_YML)
    (project_dir / "models" / "top.yml").write_text(TOP_YML)
    (project_dir / "models" / "finance" / "ledger.yml").write_text(FINANCE_YML)

    project_config = _load_dep("project-config")
    project = project_config.load_project(str(project_dir))
    target = project_config.load_target(project, profiles_dir=str(project_dir))
    assert field(target, "schema") == "main"

    result = model_compiler.compile_project(project, target)

    diags = field(result, "diagnostics")
    assert field(result, "ok"), [str(d) for d in diags]
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")

    # finance entity
    assert "entity.shop.ledger" in nodes
    ledger = nodes["entity.shop.ledger"]
    assert field(ledger, "schema") == "fin"
    assert list(field(ledger, "tags")) == ["finance", "gl"]
    fks = field(ledger, "foreign_keys")
    assert len(fks) == 1
    assert field(fks[0], "enforcement") == "test"

    # top entity
    assert "entity.shop.customer" in nodes
    customer = nodes["entity.shop.customer"]
    assert field(customer, "schema") == "main"

    # disabled entity absent
    assert "entity.shop.legacy" not in nodes
    for node in nodes.values():
        assert field(node, "name") != "legacy"
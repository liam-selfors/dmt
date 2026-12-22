# hotdocs-criterion: sha256:281974cc877f78a9ad3c7bfa6f0e1068a4380df02d871c2c9622470834324ca8
import importlib.util
import sys
from pathlib import Path

import jinja2.sandbox
import yaml

import dbt_exporter


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(p for p in Path(dbt_exporter.__file__).resolve().parents if p.name == "gen")


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _column(name, type_, nullable, description):
    return {
        "name": name,
        "type": type_,
        "nullable": nullable,
        "default": None,
        "identity": False,
        "description": description,
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _manifest(mt, table_description, column_description, check_expression):
    node = {
        "unique_id": "entity.shop.customer",
        "resource_type": "entity",
        "package": "shop",
        "name": "customer",
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": table_description,
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [_column("id", "bigint", False, column_description)],
        "primary_key": {"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [
            {"name": "ck_customer_id", "expression": check_expression, "enforcement": "auto"}
        ],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/customer.yml",
    }
    d = {
        "metadata": mt.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"entity.shop.customer": node},
    }
    return mt.manifest_from_dict(d)


def _render(text):
    env = jinja2.sandbox.ImmutableSandboxedEnvironment()
    return env.from_string(text).render()


def _find_values(obj, key):
    found = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == key:
                found.append(v)
            found.extend(_find_values(v, key))
    elif isinstance(obj, list):
        for item in obj:
            found.extend(_find_values(item, key))
    return found


TABLE_DESC = "Total {# n #}"
COLUMN_DESC = "{{ 7 * 7 }} {% raw %}"
CHECK_EXPR = "id <> 7 OR '{{' = '{{'"


def _export(table_desc, column_desc, check_expr):
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")
    manifest = _manifest(mt, table_desc, column_desc, check_expr)
    dialect = dc.BaseDialect()
    return dbt_exporter.export(manifest, dialect, contracts=True)


def test_ac_dbtx_006_yaml_files_are_template_escaped():
    files = _export(TABLE_DESC, COLUMN_DESC, CHECK_EXPR)

    assert "sources/core.yml" in files
    assert "models/core/_contracts.yml" in files

    sources_text = files["sources/core.yml"]
    contracts_text = files["models/core/_contracts.yml"]

    # Then: escaped text appears in the written files
    assert "Total {{ '{#' }} n #}" in sources_text
    assert "{{ '{{' }} 7 * 7 }} {{ '{%' }} raw %}" in sources_text
    assert "id <> 7 OR '{{ '{{' }}' = '{{ '{{' }}'" in contracts_text

    # And: rendering in a sandbox then parsing gives back the literal texts
    sources = yaml.safe_load(_render(sources_text))
    src = [s for s in sources["sources"] if s["name"] == "core"][0]
    table = [t for t in src["tables"] if t["name"] == "customer"][0]
    assert table["description"] == TABLE_DESC
    col = [c for c in table["columns"] if c["name"] == "id"][0]
    assert col["description"] == COLUMN_DESC

    contracts = yaml.safe_load(_render(contracts_text))
    expressions = _find_values(contracts, "expression")
    assert CHECK_EXPR in expressions

    # Every YAML file renders and parses cleanly
    for path, text in files.items():
        if path.endswith(".yml"):
            yaml.safe_load(_render(text))

    # Staging SQL is unchanged: only the source() call
    sql = files["models/core/stg_customer.sql"]
    assert "{{ source('core', 'customer') }}" in sql
    assert "{{ '" not in sql


def test_ac_dbtx_006_text_without_template_markers_is_unchanged():
    files = _export("Total customers", "the id", "id <> 7")

    assert set(files) >= {
        "sources/core.yml",
        "models/core/_contracts.yml",
        "models/core/stg_customer.sql",
    }

    for path, text in files.items():
        if path.endswith(".yml"):
            # No escape was inserted: the file holds no template markers at all
            for marker in ("{{", "{%", "{#"):
                assert marker not in text, (path, marker)
            # Rendering is the identity (modulo Jinja's trailing-newline strip)
            assert _render(text).rstrip("\n") == text.rstrip("\n")

    sources = yaml.safe_load(files["sources/core.yml"])
    table = sources["sources"][0]["tables"][0]
    assert table["description"] == "Total customers"
    assert table["columns"][0]["description"] == "the id"
    assert "id <> 7" in _find_values(
        yaml.safe_load(files["models/core/_contracts.yml"]), "expression"
    )

    sql = files["models/core/stg_customer.sql"]
    assert sql.startswith("select\n    id")
    assert sql.endswith("from {{ source('core', 'customer') }}\n")
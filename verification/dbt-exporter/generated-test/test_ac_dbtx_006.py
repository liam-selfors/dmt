# hotdocs-criterion: sha256:10494e19df93d50ad1fc899454b561061422495c034f9bd740861bfedebd089e
"""AC-DBTX-006: every YAML file `export` returns is written with template
escaping, so that rendering it with Jinja gives back the model's text."""

import dataclasses
import importlib.util
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import dbt_exporter


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _candidate_roots():
    roots = []
    for start in (
        Path(dbt_exporter.__file__).resolve(),
        Path(__file__).resolve(),
        Path(os.getcwd()).resolve(),
    ):
        roots.append(start)
        roots.extend(start.parents)
    return roots


def _gen_dir():
    for p in _candidate_roots():
        if p.name == "gen" and (p / "manifest-types").is_dir():
            return p
        if (p / "gen" / "manifest-types").is_dir():
            return p / "gen"
    return None


def _dependency_path(slug):
    gen = _gen_dir()
    if gen is None:
        return None
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    pkg = base / module_name / "__init__.py"
    if pkg.is_file():
        return pkg
    return None


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    path = _dependency_path(slug)
    existing = sys.modules.get(module_name)
    if path is None:
        return existing
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(path, module_name)


# Fallback stand-ins with the documented manifest-types field shapes, used
# only when the real modules cannot be located from this environment.
@dataclasses.dataclass
class _Check:
    name: str = None
    expression: str = None
    enforcement: str = "auto"


@dataclasses.dataclass
class _Column:
    name: str = None
    type: str = None
    nullable: bool = True
    default: str = None
    identity: bool = False
    description: str = ""
    classification: str = None
    tags: list = dataclasses.field(default_factory=list)
    accepted_values: list = None
    meta: dict = dataclasses.field(default_factory=dict)
    renamed_from: str = None


@dataclasses.dataclass
class _KeyConstraint:
    name: str = None
    columns: list = dataclasses.field(default_factory=list)
    enforcement: str = "auto"


@dataclasses.dataclass
class _Node:
    unique_id: str = None
    resource_type: str = None
    package: str = None
    name: str = None
    database: str = None
    schema: str = None
    source_name: str = None
    description: str = ""
    subject_area: str = None
    tags: list = dataclasses.field(default_factory=list)
    owner: str = None
    meta: dict = dataclasses.field(default_factory=dict)
    columns: list = dataclasses.field(default_factory=list)
    primary_key: object = None
    unique_keys: list = dataclasses.field(default_factory=list)
    foreign_keys: list = dataclasses.field(default_factory=list)
    checks: list = dataclasses.field(default_factory=list)
    indexes: list = dataclasses.field(default_factory=list)
    physical: dict = dataclasses.field(default_factory=dict)
    grants: list = dataclasses.field(default_factory=list)
    renamed_from: str = None
    original_file_path: str = None


@dataclasses.dataclass
class _Manifest:
    metadata: dict = dataclasses.field(default_factory=dict)
    project_name: str = None
    target_name: str = None
    adapter_type: str = None
    defaults: dict = dataclasses.field(default_factory=dict)
    nodes: dict = dataclasses.field(default_factory=dict)


def _fallback_metadata():
    return {
        "dmt_schema_version": 1,
        "dmt_version": "0.0.0",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "00000000-0000-0000-0000-000000000000",
    }


_BASE_TYPES = {
    "string": "VARCHAR",
    "smallint": "SMALLINT",
    "integer": "INTEGER",
    "bigint": "BIGINT",
    "float32": "REAL",
    "float64": "DOUBLE PRECISION",
    "boolean": "BOOLEAN",
    "date": "DATE",
    "time": "TIME",
    "timestamp": "TIMESTAMP",
    "timestamp_tz": "TIMESTAMP WITH TIME ZONE",
    "binary": "VARBINARY",
    "json": "JSON",
    "uuid": "UUID",
}


class _FallbackDialect:
    name = "ansi"
    variant = None
    quote_open = '"'
    quote_close = '"'

    def __init__(self, *, quoting=False):
        self.quoting = quoting

    def render_type(self, type_text):
        return _BASE_TYPES.get(type_text, type_text.upper())

    def quote_identifier(self, name):
        return name

    def string_literal(self, value):
        return "'" + value.replace("'", "''") + "'"

    def bind(self, manifest):
        return self


@pytest.fixture(scope="module")
def mt():
    module = _load_dependency("manifest-types")
    if module is not None and hasattr(module, "Node"):
        return module
    return SimpleNamespace(
        Check=_Check,
        Column=_Column,
        KeyConstraint=_KeyConstraint,
        Node=_Node,
        Manifest=_Manifest,
        new_metadata=_fallback_metadata,
    )


@pytest.fixture(scope="module")
def dialect(mt):
    module = _load_dependency("dialect-core")
    if module is not None and hasattr(module, "BaseDialect"):
        return module.BaseDialect()
    return _FallbackDialect()


TABLE_DESC = "Total {# n #}"
COLUMN_DESC = "{{ 7 * 7 }} {% raw %}"
CHECK_EXPR = "id <> 7 OR '{{' = '{{'"


def _manifest(mt, table_desc, column_desc, check_expr):
    node = mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        database=None,
        schema="core",
        description=table_desc,
        columns=[
            mt.Column(
                name="id",
                type="bigint",
                nullable=False,
                description=column_desc,
            )
        ],
        primary_key=mt.KeyConstraint(name="pk_customer", columns=["id"]),
        checks=[mt.Check(name="ck_customer_id", expression=check_expr)],
        original_file_path="models/customer.yml",
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.customer": node},
    )


def _export(mt, dialect, table_desc, column_desc, check_expr):
    manifest = _manifest(mt, table_desc, column_desc, check_expr)
    files = dbt_exporter.export(manifest, dialect, contracts=True)
    assert "sources/core.yml" in files
    assert "models/core/_contracts.yml" in files
    return files


def _render(text):
    sandbox = pytest.importorskip("jinja2.sandbox")
    env = sandbox.ImmutableSandboxedEnvironment(keep_trailing_newline=True)
    return env.from_string(text).render()


def _check_expressions(contracts_doc):
    found = []
    for model in contracts_doc["models"]:
        for column in model.get("columns") or []:
            for constraint in column.get("constraints") or []:
                if constraint.get("type") == "check":
                    found.append(constraint.get("expression"))
    return found


def test_yaml_text_is_escaped(mt, dialect):
    files = _export(mt, dialect, TABLE_DESC, COLUMN_DESC, CHECK_EXPR)
    sources = files["sources/core.yml"]
    contracts = files["models/core/_contracts.yml"]

    assert "Total {{ '{#' }} n #}" in sources
    assert "{{ '{{' }} 7 * 7 }} {{ '{%' }} raw %}" in sources
    assert "id <> 7 OR '{{ '{{' }}' = '{{ '{{' }}'" in contracts


def test_rendering_and_parsing_gives_back_original_text(mt, dialect):
    yaml = pytest.importorskip("yaml")
    files = _export(mt, dialect, TABLE_DESC, COLUMN_DESC, CHECK_EXPR)

    sources_doc = yaml.safe_load(_render(files["sources/core.yml"]))
    source = [s for s in sources_doc["sources"] if s["name"] == "core"][0]
    table = [t for t in source["tables"] if t["name"] == "customer"][0]
    assert table["description"] == TABLE_DESC
    column = [c for c in table["columns"] if c["name"] == "id"][0]
    assert column["description"] == COLUMN_DESC

    contracts_doc = yaml.safe_load(_render(files["models/core/_contracts.yml"]))
    assert CHECK_EXPR in _check_expressions(contracts_doc)


def test_staging_sql_is_unchanged(mt, dialect):
    files = _export(mt, dialect, TABLE_DESC, COLUMN_DESC, CHECK_EXPR)
    sql = files["models/core/stg_customer.sql"]
    assert sql.startswith("select\n")
    assert sql.endswith("from {{ source('core', 'customer') }}\n")
    assert "{{ '{{' }}" not in sql


def test_text_without_template_markers_is_not_changed(mt, dialect):
    yaml = pytest.importorskip("yaml")
    files = _export(
        mt, dialect, "Total customers", "Customer id", "id <> 7 OR 'a' = 'a'"
    )
    yml_paths = [p for p in files if p.endswith(".yml")]
    assert "sources/core.yml" in yml_paths
    assert "models/core/_contracts.yml" in yml_paths
    for path in yml_paths:
        text = files[path]
        assert "{{" not in text, path
        assert "{%" not in text, path
        assert "{#" not in text, path
        assert _render(text) == text, path

    sources_doc = yaml.safe_load(files["sources/core.yml"])
    table = sources_doc["sources"][0]["tables"][0]
    assert table["description"] == "Total customers"
    assert table["columns"][0]["description"] == "Customer id"
    contracts_doc = yaml.safe_load(files["models/core/_contracts.yml"])
    assert "id <> 7 OR 'a' = 'a'" in _check_expressions(contracts_doc)
# hotdocs-criterion: sha256:e320cf991f2e57836076d54e1e2f3258c30508b1b8bbe7fd91f23de942c7c4f5
import importlib.util
import json
import sys
import types
from pathlib import Path

import pytest

import catalog_introspector


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _mtfile():
    gen = next(
        p for p in Path(catalog_introspector.__file__).resolve().parents
        if p.name == "gen"
    )
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    if flat.is_file():
        return flat
    return base / "manifest_types" / "__init__.py"


_MISSING = object()


@pytest.fixture
def restore_manifest_types():
    saved = sys.modules.get("manifest_types", _MISSING)
    try:
        yield
    finally:
        if saved is _MISSING:
            sys.modules.pop("manifest_types", None)
        else:
            sys.modules["manifest_types"] = saved


def _build_catalog(mt):
    column = mt.Column(name="id", type="integer", nullable=False)
    node = mt.Node(
        unique_id="table.core.orders",
        resource_type="table",
        package=None,
        name="orders",
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[column],
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path=None,
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name=None,
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.orders": node},
    )


def test_write_catalog_reuses_loaded_manifest_types(tmp_path, restore_manifest_types):
    mtfile = _mtfile()
    assert mtfile.is_file()
    mt = load_module(str(mtfile), "manifest_types")
    catalog = _build_catalog(mt)

    target = tmp_path / "target"
    catalog_introspector.write_catalog(catalog, str(target))

    out = target / "catalog.json"
    assert out.is_file()
    data = json.loads(out.read_text())
    assert "table.core.orders" in field(data, "nodes")
    assert sys.modules["manifest_types"] is mt


class FakeConnection:
    adapter_type = "duckdb"

    def __init__(self):
        self.queries = []

    def execute(self, sql, params=None):
        return None

    def query(self, sql, params=None):
        self.queries.append(sql)
        return []

    def begin(self):
        return None

    def commit(self):
        return None

    def rollback(self):
        return None

    def close(self):
        return None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()
        return False


class FakeDialect:
    name = "ansi"
    variant = None
    capabilities = None
    quote_open = '"'
    quote_close = '"'

    def __init__(self):
        self.result = types.SimpleNamespace(metadata=None)

    def introspection_queries(self, schemas, database=None):
        return {"tables": "q"}

    def build_catalog(self, rows):
        return self.result


def test_introspect_replaces_foreign_manifest_types(tmp_path, restore_manifest_types):
    mtfile = _mtfile()
    assert mtfile.is_file()

    other = tmp_path / "other"
    other.mkdir()
    other_file = other / "manifest_types.py"
    other_file.write_text(
        "def new_metadata():\n"
        "    raise RuntimeError(" + repr("fake new_metadata") + ")\n"
        "\n"
        "def write_manifest(m, path):\n"
        "    raise RuntimeError(" + repr("fake write_manifest") + ")\n"
    )
    load_module(str(other_file), "manifest_types")

    connection = FakeConnection()
    dialect = FakeDialect()
    result = catalog_introspector.introspect(connection, dialect, ["core"])

    assert result is dialect.result
    metadata = field(result, "metadata")
    assert isinstance(metadata, dict)
    assert "dmt_schema_version" in metadata

    current = sys.modules["manifest_types"]
    assert Path(current.__file__).resolve() == mtfile.resolve()
# hotdocs-criterion: sha256:11026990ddef49c7ce6fea19e692b6722c6dcdca9b3adaca61f8465388a2ce14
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


_MISSING = object()


def _tool_root():
    gen = next(
        p for p in Path(catalog_introspector.__file__).resolve().parents
        if p.name == "gen"
    )
    return gen.parent


def _mtfile():
    base = _tool_root() / "gen" / "manifest-types"
    flat = base / "manifest_types.py"
    if flat.is_file():
        return flat
    return base / "manifest_types" / "__init__.py"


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
    column = mt.Column(
        name="order_id",
        type="bigint",
        nullable=False,
        default=None,
        identity=False,
        description="",
        classification=None,
        tags=[],
        accepted_values=None,
        meta={"physical_type": "BIGINT"},
        renamed_from=None,
    )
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
        adapter_type=None,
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
    assert "table.core.orders" in data["nodes"]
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
        pass

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


class FakeDialect:
    name = "ansi"
    variant = None
    quote_open = '"'
    quote_close = '"'

    def __init__(self, result):
        self.result = result

    def bind(self, manifest):
        return self

    def introspection_queries(self, schemas, database=None):
        return {"tables": "q"}

    def build_catalog(self, rows):
        return self.result


def test_introspect_replaces_foreign_manifest_types(tmp_path, restore_manifest_types):
    mtfile = _mtfile()
    assert mtfile.is_file()

    other_dir = tmp_path / "other"
    other_dir.mkdir()
    other_path = other_dir / "manifest_types.py"
    other_path.write_text(
        "def new_metadata():\n"
        "    raise RuntimeError(" + repr("other new_metadata") + ")\n"
        "\n"
        "def write_manifest(m, path):\n"
        "    raise RuntimeError(" + repr("other write_manifest") + ")\n"
    )
    load_module(str(other_path), "manifest_types")

    result = types.SimpleNamespace(metadata=None)
    connection = FakeConnection()
    dialect = FakeDialect(result)

    returned = catalog_introspector.introspect(connection, dialect, ["core"])

    assert returned is result
    metadata = field(returned, "metadata")
    assert isinstance(metadata, dict)
    assert "dmt_schema_version" in metadata
    loaded = sys.modules["manifest_types"]
    assert Path(loaded.__file__).resolve() == mtfile.resolve()
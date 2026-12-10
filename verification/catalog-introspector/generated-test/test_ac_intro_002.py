# hotdocs-criterion: sha256:7a0a062c562c8bb0324a092bcf9d0e7c42f8f399b8e8080ae447d92eabe6b363
"""AC-INTRO-002: introspect runs the dialect's queries and wraps build_catalog's result.

Covers: R-INTRO-002
"""

import importlib.util
import os
import sys
from pathlib import Path

import catalog_introspector


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _manifest_types():
    gen = next(
        p for p in Path(catalog_introspector.__file__).resolve().parents
        if p.name == "gen"
    )
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


ROWS1 = [{"table_schema": "core", "table_name": "orders", "comment": None}]
ROWS2 = [
    {
        "table_schema": "core",
        "table_name": "orders",
        "column_name": "order_id",
        "ordinal_position": 1,
        "data_type": "BIGINT",
        "is_nullable": "NO",
        "column_default": None,
        "comment": None,
        "is_identity": "NO",
    }
]


class FakeConnection:
    adapter_type = "duckdb"

    def __init__(self, canned):
        self.canned = canned
        self.calls = []

    def query(self, sql, params=None):
        self.calls.append((sql, params))
        return [dict(r) for r in self.canned[sql]]

    def execute(self, sql, params=None):
        self.calls.append(("execute", sql, params))
        return None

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
    name = "fake"
    variant = None
    quote_open = '"'
    quote_close = '"'

    def __init__(self, mt):
        self.mt = mt
        self.introspection_calls = []
        self.build_calls = []

    def introspection_queries(self, schemas, database=None):
        self.introspection_calls.append((list(schemas), database))
        return {"tables": "Q1", "columns": "Q2"}

    def build_catalog(self, rows):
        self.build_calls.append(rows)
        mt = self.mt
        nodes = {}
        for row in rows.get("tables", []):
            uid = "table." + row["table_schema"] + "." + row["table_name"]
            nodes[uid] = mt.Node(
                unique_id=uid,
                resource_type="table",
                package=None,
                name=row["table_name"],
                database=None,
                schema=row["table_schema"],
                source_name=None,
                description="",
                subject_area=None,
                tags=[],
                owner=None,
                meta={},
                columns=[],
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
            metadata={},
            project_name=None,
            target_name=None,
            adapter_type=None,
            defaults={"enforcement": "auto", "strict_constraints": False},
            nodes=nodes,
        )


def test_ac_intro_002_introspect_runs_queries_and_sets_metadata():
    mt = _manifest_types()
    conn = FakeConnection({"Q1": ROWS1, "Q2": ROWS2})
    dialect = FakeDialect(mt)

    result = catalog_introspector.introspect(conn, dialect, ["core"], database="dw")

    # The dialect received (["core"], "dw").
    assert dialect.introspection_calls == [(["core"], "dw")]

    # The connection ran Q1 and Q2, each exactly once.
    ran = sorted(c[0] for c in conn.calls if c[0] != "execute")
    assert ran == ["Q1", "Q2"]

    # build_catalog received {"tables": rows1, "columns": rows2}.
    assert len(dialect.build_calls) == 1
    assert dialect.build_calls[0] == {"tables": ROWS1, "columns": ROWS2}

    # The result is the built catalog, with metadata from new_metadata.
    nodes = field(result, "nodes")
    assert list(nodes.keys()) == ["table.core.orders"]
    metadata = field(result, "metadata")
    assert field(metadata, "dmt_schema_version") == 1
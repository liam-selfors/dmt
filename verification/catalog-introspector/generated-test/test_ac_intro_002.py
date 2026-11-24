# hotdocs-criterion: sha256:e71dedd42f477e1d2d89753e20a3d67a79f7180228ba8c35cb45fdcc2bd01d6a
import importlib.util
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
    existing = sys.modules.get("manifest_types")
    gen = next(p for p in Path(catalog_introspector.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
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

    def execute(self, sql, params=None):
        self.calls.append(("execute", sql, params))
        return None

    def query(self, sql, params=None):
        self.calls.append(("query", sql, params))
        return [dict(r) for r in self.canned.get(sql, [])]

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

    def __init__(self, mt):
        self.mt = mt
        self.iq_calls = []
        self.bc_calls = []

    def introspection_queries(self, schemas, database=None):
        self.iq_calls.append((list(schemas), database))
        return {"tables": "Q1", "columns": "Q2"}

    def build_catalog(self, rows):
        self.bc_calls.append(rows)
        tables = rows.get("tables", []) if isinstance(rows, dict) else []
        nodes = {}
        for t in tables:
            uid = "table." + t["table_schema"] + "." + t["table_name"]
            nodes[uid] = self.mt.Node(
                unique_id=uid,
                resource_type="table",
                package=None,
                name=t["table_name"],
                database=None,
                schema=t["table_schema"],
                source_name=None,
                description="",
                original_file_path=None,
            )
        return self.mt.Manifest(
            metadata={},
            project_name=None,
            target_name=None,
            adapter_type=None,
            defaults={},
            nodes=nodes,
        )


def test_ac_intro_002_introspect_runs_queries_and_builds_catalog():
    mt = _manifest_types()
    conn = FakeConnection({"Q1": ROWS1, "Q2": ROWS2})
    dialect = FakeDialect(mt)

    result = catalog_introspector.introspect(conn, dialect, ["core"], database="dw")

    assert dialect.iq_calls == [(["core"], "dw")]

    ran = [c[1] for c in conn.calls if c[0] == "query"]
    assert sorted(ran) == ["Q1", "Q2"]

    assert len(dialect.bc_calls) == 1
    received = dialect.bc_calls[0]
    assert dict(received) == {"tables": ROWS1, "columns": ROWS2}

    metadata = field(result, "metadata")
    assert field(metadata, "dmt_schema_version") == 1
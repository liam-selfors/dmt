# hotdocs-criterion: sha256:230a1f2cc50f80a75fce586f6c1c370597009ef13c4f08c2cf0420eaa1c70d38
import dataclasses
from dataclasses import dataclass, field as dc_field

import catalog_introspector


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@dataclass(eq=True)
class FakeManifest:
    metadata: dict = dc_field(default_factory=dict)
    project_name: str = None
    target_name: str = None
    adapter_type: str = None
    defaults: dict = dc_field(default_factory=dict)
    nodes: dict = dc_field(default_factory=dict)


ROWS1 = [
    {"table_schema": "core", "table_name": "orders", "comment": None},
]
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
    },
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
        return [dict(r) for r in self.canned[sql]]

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

    def __init__(self):
        self.introspection_calls = []
        self.build_calls = []

    def introspection_queries(self, schemas, database=None):
        self.introspection_calls.append((list(schemas), database))
        return {"tables": "Q1", "columns": "Q2"}

    def build_catalog(self, rows):
        self.build_calls.append(rows)
        nodes = {}
        for r in rows.get("tables", []):
            key = "table." + r["table_schema"] + "." + r["table_name"]
            nodes[key] = {"name": r["table_name"], "schema": r["table_schema"]}
        return FakeManifest(
            metadata={},
            project_name=None,
            target_name=None,
            adapter_type=None,
            defaults={"enforcement": "auto", "strict_constraints": False},
            nodes=nodes,
        )


def test_introspect_runs_dialect_queries_and_builds_catalog_with_metadata():
    conn = FakeConnection({"Q1": ROWS1, "Q2": ROWS2})
    dialect = FakeDialect()

    result = catalog_introspector.introspect(conn, dialect, ["core"], database="dw")

    # The dialect received (["core"], "dw")
    assert dialect.introspection_calls == [(["core"], "dw")]

    # The connection ran Q1 and Q2, via query
    query_sqls = [c[1] for c in conn.calls if c[0] == "query"]
    assert sorted(query_sqls) == ["Q1", "Q2"]

    # build_catalog received {"tables": rows1, "columns": rows2}
    assert len(dialect.build_calls) == 1
    assert dialect.build_calls[0] == {"tables": ROWS1, "columns": ROWS2}

    # The result is the built catalog, with metadata from new_metadata
    assert field(result, "project_name") is None
    nodes = field(result, "nodes")
    assert "table.core.orders" in nodes
    metadata = field(result, "metadata")
    assert field(metadata, "dmt_schema_version") == 1
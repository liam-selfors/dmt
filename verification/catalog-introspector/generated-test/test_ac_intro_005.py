# hotdocs-criterion: sha256:7b595427a2ab1d9576283bd4b81f025fb7985253fe0f149641ad89e4ac39d7da
"""AC-INTRO-005: introspect with an empty schemas list runs nothing and
returns an empty catalog Manifest (R-INTRO-004)."""

import dataclasses

import catalog_introspector


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


class FakeConnection:
    adapter_type = "postgres"

    def __init__(self):
        self.calls = []

    def query(self, sql, params=None):
        self.calls.append(("query", sql, params))
        raise AssertionError("query must not be called for an empty schemas list")

    def execute(self, sql, params=None):
        self.calls.append(("execute", sql, params))
        raise AssertionError("execute must not be called for an empty schemas list")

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
    name = "postgres"
    variant = None
    quote_open = '"'
    quote_close = '"'

    def __init__(self):
        self.calls = []

    def introspection_queries(self, schemas, database=None):
        self.calls.append(("introspection_queries", schemas, database))
        raise AssertionError("introspection_queries must not be called")

    def build_catalog(self, rows):
        self.calls.append(("build_catalog", rows))
        raise AssertionError("build_catalog must not be called")


def test_ac_intro_005_empty_schemas_returns_empty_catalog():
    connection = FakeConnection()
    dialect = FakeDialect()

    result = catalog_introspector.introspect(connection, dialect, [])

    assert connection.calls == []
    assert dialect.calls == []

    assert not isinstance(result, dict)
    assert type(result).__name__ == "Manifest"
    assert dataclasses.is_dataclass(result)

    nodes = field(result, "nodes")
    assert dict(nodes) == {}
    assert field(result, "project_name") is None

    metadata = field(result, "metadata")
    assert metadata is not None
    assert field(metadata, "dmt_schema_version") == 1
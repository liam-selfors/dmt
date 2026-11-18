# hotdocs-criterion: sha256:3ba2fbf5fbd4c9a06b25ffe1cb10b71cc490f8bcf5b34c54a3c971f6595f46e0
import dataclasses

import pytest

import connectors


@dataclasses.dataclass
class TargetConfig:
    profile_name: str
    target_name: str
    type: str
    schema: str
    database: object
    threads: int
    credentials: dict

    def __getitem__(self, key):
        return getattr(self, key)

    def get(self, key, default=None):
        return getattr(self, key, default)

    def __contains__(self, key):
        return hasattr(self, key)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_target():
    return TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": ":memory:"},
    )


def test_ac_conn_004_query_lowercases_keys_and_execute_error_raises_query_error():
    conn = connectors.connect(make_target())
    try:
        rows = conn.query("SELECT 1 AS A, 'x' AS b")
        assert isinstance(rows, list)
        assert len(rows) == 1
        row = rows[0]
        assert dict(row) == {"a": 1, "b": "x"}
        assert rows == [{"a": 1, "b": "x"}]

        with pytest.raises(connectors.QueryError) as excinfo:
            conn.execute("SELEC 1")
        err = excinfo.value
        assert field(err, "sql") == "SELEC 1"
        message = field(err, "message")
        assert isinstance(message, str)
        assert message != ""
    finally:
        conn.close()


def test_ac_conn_004_execute_returns_none_on_success():
    conn = connectors.connect(make_target())
    try:
        assert conn.execute("SELECT 1") is None
    finally:
        conn.close()
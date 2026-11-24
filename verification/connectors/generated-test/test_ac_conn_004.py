# hotdocs-criterion: sha256:2f8cbac89e13cac40c4bd8e1127e2006c54729000e4a1e90a3cdf340312291ea
import dataclasses

import pytest

import connectors


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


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


def test_ac_conn_004_query_returns_lowercased_dicts_and_execute_raises_query_error(tmp_path):
    pytest.importorskip("duckdb")
    conn = connectors.connect(make_target(), repo_root=str(tmp_path))
    try:
        rows = conn.query("SELECT 1 AS A, 'x' AS b")
        assert isinstance(rows, list)
        assert len(rows) == 1
        assert dict(rows[0]) == {"a": 1, "b": "x"}

        with pytest.raises(connectors.QueryError) as excinfo:
            conn.execute("SELEC 1")
        assert field(excinfo.value, "sql") == "SELEC 1"
    finally:
        conn.close()
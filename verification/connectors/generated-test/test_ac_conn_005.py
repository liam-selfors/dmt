# hotdocs-criterion: sha256:a211d3dc26e05d215acb0da5aeadc1ac23cfe2d11b938f752262a7f1fc38198a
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_target(db_path):
    return TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": str(db_path)},
    )


def test_ac_conn_005_explicit_transactions_and_autocommit(tmp_path):
    pytest.importorskip("duckdb")
    db_path = tmp_path / "dev.duckdb"
    target = make_target(db_path)

    # Given a duckdb connection to a file database with table t (x integer)
    conn = connectors.connect(target)
    try:
        conn.execute("CREATE TABLE t (x integer)")

        # When: begin, insert 1, rollback
        conn.begin()
        conn.execute("INSERT INTO t VALUES (1)")
        conn.rollback()

        # begin, insert 2, commit
        conn.begin()
        conn.execute("INSERT INTO t VALUES (2)")
        conn.commit()

        # insert 3 without begin (autocommit)
        conn.execute("INSERT INTO t VALUES (3)")
    finally:
        conn.close()

    # Then the table holds 2 and 3 after reconnecting
    conn2 = connectors.connect(target)
    try:
        rows = conn2.query("SELECT x FROM t ORDER BY x")
    finally:
        conn2.close()

    values = [field(row, "x") for row in rows]
    assert values == [2, 3]
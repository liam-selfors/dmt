# hotdocs-criterion: sha256:32f37c9aee25096c6b2c78ef3d5545a507e642b78d464fd3372621614c294ce9
"""AC-CONN-005: begin/commit/rollback control one explicit transaction;
outside begin...commit/rollback the connection runs in autocommit mode."""

import dataclasses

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


def make_target(db_path):
    return TargetConfig(
        profile_name="p",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": str(db_path)},
    )


def test_ac_conn_005_transactions_and_autocommit(tmp_path):
    db_path = tmp_path / "ac_conn_005.duckdb"
    target = make_target(db_path)

    # Given a duckdb connection to a file database with table t (x integer)
    conn = connectors.connect(target)
    try:
        conn.execute("CREATE TABLE t (x integer)")
    finally:
        conn.close()

    conn = connectors.connect(target)
    try:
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
    conn = connectors.connect(target)
    try:
        rows = conn.query("SELECT x FROM t ORDER BY x")
    finally:
        conn.close()

    values = [field(row, "x") for row in rows]
    assert values == [2, 3]
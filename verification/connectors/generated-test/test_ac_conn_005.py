# hotdocs-criterion: sha256:a7189dbda5a3bbe32321c42805a1457d9d79f21c9e99b9cba57b42bb23aef235
import dataclasses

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

    def __getitem__(self, name):
        return getattr(self, name)

    def get(self, name, default=None):
        return getattr(self, name, default)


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
    db_path = tmp_path / "txn.duckdb"
    target = make_target(db_path)

    conn = connectors.connect(target)
    try:
        conn.execute("CREATE TABLE t (x integer)")

        conn.begin()
        conn.execute("INSERT INTO t VALUES (1)")
        conn.rollback()

        conn.begin()
        conn.execute("INSERT INTO t VALUES (2)")
        conn.commit()

        conn.execute("INSERT INTO t VALUES (3)")
    finally:
        conn.close()

    conn2 = connectors.connect(make_target(db_path))
    try:
        rows = conn2.query("SELECT x FROM t ORDER BY x")
    finally:
        conn2.close()

    values = sorted(field(row, "x") for row in rows)
    assert values == [2, 3]
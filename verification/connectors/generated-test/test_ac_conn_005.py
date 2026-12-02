# hotdocs-criterion: sha256:428a6984d6fcdf3c46b535568e18c266ba026f382d123d458f6285c9bcebb73b
"""AC-CONN-005: begin/commit/rollback control one explicit transaction on duckdb;
outside begin...commit/rollback the connection runs in autocommit mode."""

import importlib.util
import sys
from pathlib import Path

import pytest

import connectors


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _project_config_module():
    gen = next(p for p in Path(connectors.__file__).resolve().parents if p.name == "gen")
    base = gen / "project-config"
    flat = base / "project_config.py"
    path = flat if flat.is_file() else base / "project_config" / "__init__.py"
    existing = sys.modules.get("project_config")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "project_config")


def _target(db_path):
    project_config = _project_config_module()
    return project_config.TargetConfig(
        profile_name="p",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": db_path},
    )


def test_ac_conn_005_duckdb_transactions_and_autocommit(tmp_path):
    pytest.importorskip("duckdb")
    db_path = str(tmp_path / "ac_conn_005.duckdb")

    # Given a duckdb connection to a file database with table t (x integer)
    conn = connectors.connect(_target(db_path))
    try:
        assert field(conn, "adapter_type") == "duckdb"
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
    conn2 = connectors.connect(_target(db_path))
    try:
        rows = conn2.query("SELECT x FROM t ORDER BY x")
    finally:
        conn2.close()

    values = [field(row, "x") for row in rows]
    assert values == [2, 3]
# hotdocs-criterion: sha256:ff78bf07af64faae2a0a801bf9c926aed42aee93f4917619aa55b5a2ae3e207c
import importlib.util
import sys
from pathlib import Path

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
    return load_module(str(path), "project_config")


def _target(db_path):
    project_config = _project_config_module()
    return project_config.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": str(db_path)},
    )


def test_ac_conn_005_explicit_transaction_and_autocommit(tmp_path):
    db_path = tmp_path / "test.duckdb"
    target = _target(db_path)

    conn = connectors.connect(target)
    try:
        conn.execute("CREATE TABLE t (x integer)")
    finally:
        conn.close()

    conn = connectors.connect(target)
    try:
        conn.begin()
        conn.execute("INSERT INTO t VALUES (1)")
        conn.rollback()

        conn.begin()
        conn.execute("INSERT INTO t VALUES (2)")
        conn.commit()

        conn.execute("INSERT INTO t VALUES (3)")
    finally:
        conn.close()

    conn = connectors.connect(target)
    try:
        rows = conn.query("SELECT x FROM t ORDER BY x")
    finally:
        conn.close()

    values = [field(row, "x") for row in rows]
    assert values == [2, 3]
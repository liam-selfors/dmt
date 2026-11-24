# hotdocs-criterion: sha256:601cf8453b2228aff57d511f28f7ff637016bc6b26f67fdcf74672a50d35b9d6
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
    existing = sys.modules.get("project_config")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "project_config")


def _target(db_path):
    pc = _project_config_module()
    return pc.TargetConfig(
        profile_name="p",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": db_path},
    )


def test_ac_conn_005_explicit_transaction_and_autocommit(tmp_path):
    db_path = str(tmp_path / "t.duckdb")
    target = _target(db_path)

    with connectors.connect(target) as conn:
        conn.execute("CREATE TABLE t (x integer)")

        conn.begin()
        conn.execute("INSERT INTO t VALUES (1)")
        conn.rollback()

        conn.begin()
        conn.execute("INSERT INTO t VALUES (2)")
        conn.commit()

        conn.execute("INSERT INTO t VALUES (3)")

    with connectors.connect(target) as conn2:
        rows = conn2.query("SELECT x FROM t ORDER BY x")

    values = [field(r, "x") for r in rows]
    assert values == [2, 3]
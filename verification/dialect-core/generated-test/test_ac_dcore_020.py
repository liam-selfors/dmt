# hotdocs-criterion: sha256:456d7c8de6f07aa730f730a28a065a81b7e3c8194493e376988bc5b09169e025
import importlib.util
import os
import re
import sys
from pathlib import Path

import dialect_core


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _manifest_types():
    gen = next(p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and os.path.realpath(f) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _build_table():
    mt = _manifest_types()
    a = mt.Column(name="a", type="boolean", default="true", default_sql=True)
    b = mt.Column(name="b", type="timestamp_tz", default="current_timestamp", default_sql=True)
    c = mt.Column(name="c", type="boolean", default="true", default_sql=False)
    t = mt.Node(
        unique_id="table.core.t",
        resource_type="entity",
        package="p",
        name="t",
        database=None,
        schema="core",
        columns=[a, b, c],
    )
    return t, a, b, c


def test_ac_dcore_020_raw_sql_defaults_render_verbatim():
    t, a, b, c = _build_table()
    d = dialect_core.BaseDialect()

    create = d.create_table(t, {})
    create_sql = next(s for s in create if s.startswith("CREATE TABLE"))
    lines = create_sql.split("\n")

    assert "a BOOLEAN DEFAULT true" in create_sql
    assert "c BOOLEAN DEFAULT TRUE" in create_sql
    assert any(
        re.search(r"(^|\s)b \S.* DEFAULT current_timestamp", line) for line in lines
    ), create_sql

    add = d.add_column(t, a)
    add_sql = "\n".join(add)
    assert "DEFAULT true" in add_sql, add_sql

    alter = d.alter_column_default(t, b)
    alter_sql = "\n".join(alter)
    assert "SET DEFAULT current_timestamp" in alter_sql, alter_sql
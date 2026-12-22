# hotdocs-criterion: sha256:6a6bd9984ed7ed5b2df65de372490e44fbfafde19fe2b3865bfe7784134e928c
import importlib.util
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import dialect_core


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _manifest_types():
    parents = Path(dialect_core.__file__).resolve().parents
    gen = next((p for p in parents if p.name == "gen"), None)
    candidates = []
    if gen is not None:
        base = gen / "manifest-types"
        candidates.append(base / "manifest_types.py")
        candidates.append(base / "manifest_types" / "__init__.py")
    for path in candidates:
        if path.is_file():
            existing = sys.modules.get("manifest_types")
            if existing is not None and getattr(existing, "__file__", None):
                try:
                    if os.path.samefile(existing.__file__, str(path)):
                        return existing
                except OSError:
                    pass
            return load_module(str(path), "manifest_types")
    return None


_MT = _manifest_types()


def make_column(name, type_, nullable, default):
    if _MT is not None and hasattr(_MT, "Column"):
        return _MT.Column(name=name, type=type_, nullable=nullable, default=default)
    return SimpleNamespace(
        name=name, type=type_, nullable=nullable, default=default,
        identity=False, description="", classification=None, tags=[],
        accepted_values=None, meta={}, renamed_from=None,
    )


def make_node(database):
    kwargs = dict(
        unique_id="entity.shop.orders", resource_type="entity", package="shop",
        name="orders", database=database, schema="core",
    )
    if _MT is not None and hasattr(_MT, "Node"):
        return _MT.Node(**kwargs)
    return SimpleNamespace(
        source_name=None, description="", subject_area=None, tags=[],
        owner=None, meta={}, columns=[], primary_key=None, unique_keys=[],
        foreign_keys=[], checks=[], indexes=[], physical={}, grants=[],
        renamed_from=None, original_file_path="models/orders.yml", **kwargs
    )


def test_ac_dcore_010_base_renderers():
    d = dialect_core.BaseDialect()
    o = make_node(None)
    od = make_node("wh")
    amt = make_column("amount", "decimal(10,2)", False, "0")
    amt2 = make_column("amount", "decimal(10,2)", True, None)
    pre = "ALTER TABLE core.orders"

    assert d.create_schema("core") == ["CREATE SCHEMA IF NOT EXISTS core"]
    assert d.create_schema("core", "wh") == ["CREATE SCHEMA IF NOT EXISTS wh.core"]
    assert d.relation(od) == "wh.core.orders"
    assert d.drop_table(o) == ["DROP TABLE core.orders"]
    assert d.rename_table(o, "orders_v2") == ["ALTER TABLE core.orders RENAME TO orders_v2"]
    assert d.add_column(o, amt) == [
        "ALTER TABLE core.orders ADD COLUMN amount DECIMAL(10,2) DEFAULT 0 NOT NULL"
    ]
    assert d.drop_column(o, "amount") == ["ALTER TABLE core.orders DROP COLUMN amount"]
    assert d.rename_column(o, "amount", "total") == [
        "ALTER TABLE core.orders RENAME COLUMN amount TO total"
    ]
    assert d.alter_column_type(o, amt) == [
        "ALTER TABLE core.orders ALTER COLUMN amount SET DATA TYPE DECIMAL(10,2)"
    ]
    assert d.alter_column_nullable(o, amt) == [pre + " ALTER COLUMN amount SET NOT NULL"]
    assert d.alter_column_nullable(o, amt2) == [pre + " ALTER COLUMN amount DROP NOT NULL"]
    assert d.alter_column_default(o, amt) == [
        "ALTER TABLE core.orders ALTER COLUMN amount SET DEFAULT 0"
    ]
    assert d.alter_column_default(o, amt2) == [
        "ALTER TABLE core.orders ALTER COLUMN amount DROP DEFAULT"
    ]
    assert d.constraint_body("unique", {"name": "uq", "columns": ["a", "b"]}) == "UNIQUE (a, b)"
    assert d.drop_constraint(o, "unique", "uq") == ["ALTER TABLE core.orders DROP CONSTRAINT uq"]
    assert d.count_query("SELECT 1") == "SELECT COUNT(*) AS dmt_count FROM (SELECT 1) dmt_c"
    assert d.limit_query("SELECT 1", 5) == "SELECT * FROM (SELECT 1) dmt_s LIMIT 5"
    assert d.validate_physical({}) == []
    assert d.validate_physical({"cluster_by": ["a"], "sort": 1}) == [
        "unknown physical option cluster_by",
        "unknown physical option sort",
    ]
    assert d.render_default("current_timestamp") == "CURRENT_TIMESTAMP"
    assert d.render_default("false") == "FALSE"
    assert d.render_default("42") == "42"
    assert d.normalize_default("('x'::varchar)") == "'x'"
    assert d.normalize_default("(0)") == "0"
    assert d.normalize_default("CURRENT_DATE") == "current_date"
    assert d.normalize_default(None) is None
    assert d.mode_suffix("unique", "native") == ""
    assert d.mode_suffix("unique", "informational") == " NOT ENFORCED"
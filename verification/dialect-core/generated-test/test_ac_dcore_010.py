# hotdocs-criterion: sha256:3bb5f089146ff39107c653ecf10bddeb807e4529431e6ceb9327a9e6ef42259f
import importlib.util
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import dialect_core


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _candidate_paths():
    starts = []
    for p in (getattr(dialect_core, "__file__", None), __file__, os.getcwd()):
        if p:
            starts.append(Path(p).resolve())
    seen = set()
    for start in starts:
        for parent in [start] + list(start.parents):
            gens = []
            if parent.name == "gen":
                gens.append(parent)
            gens.append(parent / "gen")
            for gen in gens:
                base = gen / "manifest-types"
                for path in (base / "manifest_types.py", base / "manifest_types" / "__init__.py"):
                    key = str(path)
                    if key in seen:
                        continue
                    seen.add(key)
                    if path.is_file():
                        yield path


def _manifest_types():
    existing = sys.modules.get("manifest_types")
    if existing is not None and hasattr(existing, "Node") and hasattr(existing, "Column"):
        return existing
    for path in _candidate_paths():
        try:
            return load_module(str(path), "manifest_types")
        except Exception:
            continue
    return None


@pytest.fixture(scope="module")
def mt():
    return _manifest_types()


NODE_FIELDS = dict(
    unique_id="entity.shop.orders",
    resource_type="entity",
    package="shop",
    name="orders",
    schema="core",
    source_name=None,
    description="",
    subject_area=None,
    tags=[],
    owner=None,
    meta={},
    columns=[],
    primary_key=None,
    unique_keys=[],
    foreign_keys=[],
    checks=[],
    indexes=[],
    physical={},
    grants=[],
    renamed_from=None,
    original_file_path="models/orders.yml",
)


def _node(mt, database):
    kwargs = dict(NODE_FIELDS)
    kwargs["database"] = database
    kwargs["tags"] = []
    kwargs["meta"] = {}
    kwargs["columns"] = []
    kwargs["unique_keys"] = []
    kwargs["foreign_keys"] = []
    kwargs["checks"] = []
    kwargs["indexes"] = []
    kwargs["physical"] = {}
    kwargs["grants"] = []
    if mt is not None:
        return mt.Node(**kwargs)
    return SimpleNamespace(**kwargs)


def _col(mt, nullable, default):
    kwargs = dict(
        name="amount",
        type="decimal(10,2)",
        nullable=nullable,
        default=default,
        identity=False,
        description="",
        classification=None,
        tags=[],
        accepted_values=None,
        meta={},
        renamed_from=None,
    )
    if mt is not None:
        return mt.Column(**kwargs)
    return SimpleNamespace(**kwargs)


def test_ac_dcore_010_base_dialect_renderers(mt):
    d = dialect_core.BaseDialect()
    o = _node(mt, None)
    od = _node(mt, "wh")
    amt = _col(mt, False, "0")
    amt2 = _col(mt, True, None)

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
    assert d.alter_column_nullable(o, amt) == [
        "ALTER TABLE core.orders ALTER COLUMN amount SET NOT NULL"
    ]
    assert d.alter_column_nullable(o, amt2) == [
        "ALTER TABLE core.orders ALTER COLUMN amount DROP NOT NULL"
    ]
    assert d.alter_column_default(o, amt) == [
        "ALTER TABLE core.orders ALTER COLUMN amount SET DEFAULT 0"
    ]
    assert d.alter_column_default(o, amt2) == [
        "ALTER TABLE core.orders ALTER COLUMN amount DROP DEFAULT"
    ]
    assert d.constraint_body("unique", {"name": "uq", "columns": ["a", "b"]}) == "UNIQUE (a, b)"
    assert d.drop_constraint(o, "unique", "uq") == [
        "ALTER TABLE core.orders DROP CONSTRAINT uq"
    ]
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
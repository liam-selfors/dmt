# hotdocs-criterion: sha256:2e6f3f25819a3b065193cd87d1d3ca229aa5601faafd355d2f59599efdaa1f2d
import dataclasses
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import migration_planner


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _find_gen():
    candidates = []
    try:
        candidates.extend(Path(migration_planner.__file__).resolve().parents)
    except Exception:
        pass
    candidates.extend(Path(os.getcwd()).resolve().parents)
    candidates.insert(0, Path(os.getcwd()).resolve())
    for p in candidates:
        if p.name == "gen" and p.is_dir():
            return p
    for p in candidates:
        if (p / "gen").is_dir():
            return p / "gen"
    raise RuntimeError("no gen directory found")


_DEPS = {}


def _load_dep(slug):
    if slug in _DEPS:
        return _DEPS[slug]
    module_name = slug.replace("-", "_")
    gen = _find_gen()
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
                _DEPS[slug] = existing
                return existing
        except Exception:
            pass
    mod = load_module(str(path), module_name)
    _DEPS[slug] = mod
    return mod


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _get(value, name, default=None):
    if value is None:
        return default
    if isinstance(value, dict):
        return value.get(name, default)
    return getattr(value, name, default)


_PG = {}


def _pg_class():
    if "cls" in _PG:
        return _PG["cls"]
    dc = _load_dep("dialect-core")

    class Pg(dc.BaseDialect):
        name = "postgres"
        variant = None

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.name = "postgres"
            self.variant = None
            self.capabilities = dataclasses.replace(
                dc.BaseDialect.capabilities, dialect="postgres", indexes=True
            )

        def fold_identifier(self, name):
            return name.lower()

        def create_extension(self, name, schema):
            return ["CREATE EXTENSION IF NOT EXISTS " + name + (" SCHEMA " + schema if schema else "")]

        def create_index(self, n, i):
            pg = _get(i, "postgres")
            opclasses = _get(pg, "opclass", None) or []
            cols = []
            for pos, c in enumerate(_get(i, "columns", []) or []):
                text = self.quote_identifier(c)
                if pos < len(opclasses) and opclasses[pos]:
                    text = text + " " + opclasses[pos]
                cols.append(text)
            unique = "UNIQUE " if _get(i, "unique", False) else ""
            return [
                "CREATE " + unique + "INDEX " + self.quote_identifier(_get(i, "name"))
                + " ON " + self.relation(n) + " (" + ", ".join(cols) + ")"
            ]

    _PG["cls"] = Pg
    return Pg


def Pg():
    return _pg_class()()


def _new_manifest(mt, platform, **kw):
    m = mt.Manifest(**kw)
    m.api = None
    m.platform = platform
    return m


def _manifest(opclass="gin_trgm_ops", extensions=None):
    mt = _load_dep("manifest-types")
    node = mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        schema="core",
        columns=[
            mt.Column(name="id", type="bigint", nullable=False),
            mt.Column(name="label", type="string"),
        ],
        primary_key=mt.KeyConstraint(name="pk_t", columns=["id"], enforcement="native"),
        indexes=[
            mt.Index(
                name="ix_l",
                columns=["label"],
                unique=False,
                postgres={"method": "gin", "opclass": [opclass]},
            )
        ],
        original_file_path="models/t.yml",
    )
    platform = None
    if extensions is not None:
        platform = {"postgres": {"extensions": extensions}}
    return _new_manifest(
        mt,
        platform,
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.t": node},
    )


def _catalog(opclasses, platform_none=False):
    mt = _load_dep("manifest-types")
    platform = None if platform_none else {"postgres": {"extensions": [], "opclasses": opclasses}}
    return _new_manifest(
        mt,
        platform,
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={},
    )


def _opc(schema, visible):
    return {"name": "gin_trgm_ops", "schema": schema, "method": "gin", "is_visible": visible}


def _index_sql(p):
    sqls = [field(s, "sql") for s in field(p, "steps")]
    found = [s for s in sqls if "INDEX" in s and "ix_l" in s and "CREATE" in s]
    assert found, sqls
    return "\n".join(found)


def test_single_invisible_opclass_is_schema_qualified():
    p = migration_planner.plan(_manifest(), _catalog([_opc("ext", False)]), Pg())
    assert "ext.gin_trgm_ops" in _index_sql(p)


def test_visible_opclass_keeps_bare_name():
    p = migration_planner.plan(_manifest(), _catalog([_opc("ext", True)]), Pg())
    assert "(label gin_trgm_ops)" in _index_sql(p)


def test_several_invisible_opclasses_raise():
    with pytest.raises(migration_planner.PlanError) as ei:
        migration_planner.plan(_manifest(), _catalog([_opc("a", False), _opc("b", False)]), Pg())
    msg = str(ei.value)
    assert "a.gin_trgm_ops" in msg
    assert "b.gin_trgm_ops" in msg


def test_not_found_with_declared_extension_in_schema():
    m = _manifest(extensions=[{"name": "pg_trgm", "schema": "ext"}])
    p = migration_planner.plan(m, _catalog([]), Pg())
    assert "ext.gin_trgm_ops" in _index_sql(p)


def test_not_found_with_extensions_in_different_schemas_raises():
    exts = [{"name": "btree_gin", "schema": None}, {"name": "pg_trgm", "schema": "ext"}]
    with pytest.raises(migration_planner.PlanError) as ei:
        migration_planner.plan(_manifest(extensions=exts), _catalog([]), Pg())
    msg = str(ei.value)
    assert "the declared extensions go into different schemas" in msg
    assert "such as ext.gin_trgm_ops" in msg


def test_qualified_opclass_written_plans_with_different_schema_extensions():
    exts = [{"name": "btree_gin", "schema": None}, {"name": "pg_trgm", "schema": "ext"}]
    m = _manifest(opclass="ext.gin_trgm_ops", extensions=exts)
    p = migration_planner.plan(m, _catalog([]), Pg())
    assert "ext.gin_trgm_ops" in _index_sql(p)


def test_not_found_nothing_declared_raises():
    with pytest.raises(migration_planner.PlanError) as ei:
        migration_planner.plan(_manifest(), _catalog([]), Pg())
    msg = str(ei.value)
    assert "was not found" in msg
    assert "declare the extension" in msg


def test_catalog_platform_none_leaves_opclass_as_written():
    p = migration_planner.plan(_manifest(), _catalog([], platform_none=True), Pg())
    assert "(label gin_trgm_ops)" in _index_sql(p)